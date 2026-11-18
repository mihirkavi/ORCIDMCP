"""Small, dependency-free client for the ORCID Public API v3.0 (read-only).

Credentials: ORCID_CLIENT_ID (env) and the client secret from ORCID_CLIENT_SECRET or the macOS Keychain
(service `orcid-client-secret`, account = client id). The /read-public access token obtained with the
client-credentials grant is cached in the Keychain (service `orcid-read-public-token`). Secrets are never
logged or returned.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

SECRET_SERVICE = "orcid-client-secret"
TOKEN_SERVICE = "orcid-read-public-token"
CLIENT_ID_SERVICE = "orcid-client-id"
USER_AGENT = "orcid-mcp/0.1 (+https://github.com/mihirkavi/orcid-mcp)"
TIMEOUT = 30
ORCID_RE = re.compile(r"(\d{4}-\d{4}-\d{4}-\d{3}[\dX])")


class OrcidError(Exception):
    pass


class MissingCredentials(OrcidError):
    pass


def _env(name: str) -> str:
    v = os.environ.get(name, "").strip()
    return "" if v.startswith("${") else v


def is_sandbox() -> bool:
    return _env("ORCID_SANDBOX").lower() in ("1", "true", "yes", "on")


def hosts() -> tuple[str, str]:
    """(oauth host, public API host)"""
    return (("https://sandbox.orcid.org", "https://pub.sandbox.orcid.org") if is_sandbox()
            else ("https://orcid.org", "https://pub.orcid.org"))


def profile_url(orcid: str) -> str:
    return f"{hosts()[0]}/{orcid}"


# --------------------------------------------------------------------------- ORCID iD helpers

def checksum_ok(orcid: str) -> bool:
    """ISO 7064 MOD 11-2 check digit used by ORCID iDs."""
    digits = orcid.replace("-", "")
    if not re.fullmatch(r"\d{15}[\dX]", digits):
        return False
    total = 0
    for ch in digits[:-1]:
        total = (total + int(ch)) * 2
    check = (12 - total % 11) % 11
    return digits[-1] == ("X" if check == 10 else str(check))


def normalize_id(value: str) -> str:
    m = ORCID_RE.search((value or "").upper())
    if not m or not checksum_ok(m.group(1)):
        raise OrcidError(f"Not a valid ORCID iD: {value!r} (expected 0000-0002-1825-0097 or an orcid.org URL).")
    return m.group(1)


# --------------------------------------------------------------------------- Keychain

def _kc_read(service: str, account: str) -> str | None:
    try:
        r = subprocess.run(["security", "find-generic-password", "-s", service, "-a", account, "-w"],
                           capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout.strip() if r.returncode == 0 and r.stdout.strip() else None


def _kc_write(service: str, account: str, value: str, label: str) -> None:
    if not value or any(c.isspace() or c == '"' for c in value):
        raise OrcidError("That value doesn't look right (no spaces or quotes expected).")
    cmd = f'add-generic-password -U -s {service} -a "{account}" -l "{label}" -j "Used by orcid-mcp" -w {value}\n'
    r = subprocess.run(["security", "-i"], input=cmd, capture_output=True, text=True, timeout=15)
    if r.returncode != 0 or "error" in (r.stderr or "").lower():
        raise OrcidError("Could not save to the Keychain.")


def _kc_delete(service: str, account: str) -> bool:
    r = subprocess.run(["security", "delete-generic-password", "-s", service, "-a", account],
                       capture_output=True, text=True, timeout=10)
    return r.returncode == 0


def _env_account() -> str:
    return "sandbox" if is_sandbox() else "production"


def client_id(required: bool = True) -> str | None:
    cid = _env("ORCID_CLIENT_ID") or _kc_read(CLIENT_ID_SERVICE, _env_account())
    if not cid and required:
        raise MissingCredentials("No ORCID client id. Run `scripts/orcid-setup-credentials`.")
    return cid


def client_secret(cid: str, required: bool = True) -> str | None:
    s = _env("ORCID_CLIENT_SECRET") or _kc_read(SECRET_SERVICE, cid)
    if not s and required:
        raise MissingCredentials("No ORCID client secret. Run `scripts/orcid-setup-credentials` "
                                 "(hidden prompt, macOS Keychain).")
    return s


def store_credentials(cid: str, secret: str) -> None:
    cid = cid.strip()
    if not re.fullmatch(r"APP-[A-Z0-9]{16}", cid):
        raise OrcidError("Client id should look like APP-XXXXXXXXXXXXXXXX.")
    _kc_write(CLIENT_ID_SERVICE, _env_account(), cid, "ORCID client id")
    _kc_write(SECRET_SERVICE, cid, secret.strip(), "ORCID client secret")
    _kc_delete(TOKEN_SERVICE, cid)  # force a fresh token for the new secret


def delete_credentials() -> bool:
    cid = client_id(required=False)
    if not cid:
        return False
    _kc_delete(TOKEN_SERVICE, cid)
    _kc_delete(SECRET_SERVICE, cid)
    _kc_delete(CLIENT_ID_SERVICE, _env_account())
    return True


def credential_status() -> dict:
    cid = client_id(required=False)
    if not cid:
        return {"client_id": None, "secret_stored": False}
    s = client_secret(cid, required=False)
    return {"client_id": cid, "secret_stored": bool(s),
            "secret_source": ("environment" if _env("ORCID_CLIENT_SECRET") else "keychain") if s else None,
            "cached_token": bool(_kc_read(TOKEN_SERVICE, cid))}


# --------------------------------------------------------------------------- HTTP

def _http(req: urllib.request.Request) -> Any:
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as e:
        try:
            body = json.loads(e.read() or b"{}")
        except ValueError:
            body = {}
        msg = (body.get("error_description") or body.get("developer-message") or body.get("user-message")
               or body.get("error") or e.reason)
        hint = {401: " Credentials rejected; re-run scripts/orcid-setup-credentials.",
                404: " No such ORCID record or item.", 409: " The record is locked or deactivated."}.get(e.code, "")
        raise OrcidError(f"ORCID HTTP {e.code}: {str(msg)[:400]}.{hint}") from None
    except urllib.error.URLError as e:
        raise OrcidError(f"Network error reaching ORCID: {e.reason}") from None
    return json.loads(raw) if raw else {}


class OrcidClient:
    def __init__(self):
        self.oauth, self.api = hosts()
        self._token: str | None = None

    def fetch_token(self, force: bool = False) -> str:
        cid = client_id()
        if not force:
            cached = _kc_read(TOKEN_SERVICE, cid)  # type: ignore[arg-type]
            if cached:
                return cached
        data = urllib.parse.urlencode({"client_id": cid, "client_secret": client_secret(cid),  # type: ignore[arg-type]
                                       "grant_type": "client_credentials", "scope": "/read-public"}).encode()
        req = urllib.request.Request(f"{self.oauth}/oauth/token", data=data, method="POST",
                                     headers={"Accept": "application/json", "User-Agent": USER_AGENT,
                                              "Content-Type": "application/x-www-form-urlencoded"})
        tok = _http(req).get("access_token")
        if not tok:
            raise OrcidError("ORCID did not return an access token.")
        try:
            _kc_write(TOKEN_SERVICE, cid, tok, "ORCID /read-public token")  # type: ignore[arg-type]
        except OrcidError:
            pass
        return tok

    def get(self, path: str, params: dict | None = None, _retry: bool = True) -> Any:
        if self._token is None:
            self._token = self.fetch_token()
        url = f"{self.api}/v3.0/{path.lstrip('/')}"
        if params:
            url += "?" + urllib.parse.urlencode({k: v for k, v in params.items() if v not in (None, "")})
        req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": USER_AGENT,
                                                   "Authorization": f"Bearer {self._token}"})
        try:
            return _http(req)
        except OrcidError as e:
            if _retry and "HTTP 401" in str(e):  # cached token revoked/expired
                self._token = self.fetch_token(force=True)
                return self.get(path, params, _retry=False)
            raise

    def search(self, q: str, start: int = 0, rows: int = 10) -> dict:
        return self.get("expanded-search/", {"q": q, "start": start, "rows": rows})

    def record(self, orcid: str) -> dict:
        return self.get(f"{normalize_id(orcid)}/record")

    def section(self, orcid: str, section: str) -> dict:
        return self.get(f"{normalize_id(orcid)}/{section}")

    def work(self, orcid: str, put_code: int) -> dict:
        return self.get(f"{normalize_id(orcid)}/work/{int(put_code)}")


# --------------------------------------------------------------------------- shaping

def _v(d: Any, *path: str) -> Any:
    for p in path:
        if not isinstance(d, dict):
            return None
        d = d.get(p)
    return d


def _date(d: Any) -> str | None:
    if not isinstance(d, dict):
        return None
    parts = [_v(d, k, "value") for k in ("year", "month", "day")]
    return "-".join(p for p in parts if p) or None


def _ext_ids(container: Any) -> list[dict]:
    return [{"type": e.get("external-id-type"), "value": e.get("external-id-value"),
             "url": _v(e, "external-id-url", "value"), "relationship": e.get("external-id-relationship")}
            for e in (_v(container, "external-id") or [])]


def shape_search(r: dict) -> dict:
    return {"total": r.get("num-found"),
            "results": [{"orcid": x.get("orcid-id"), "given_names": x.get("given-names"),
                         "family_names": x.get("family-names"), "credit_name": x.get("credit-name"),
                         "other_names": x.get("other-name"), "institutions": x.get("institution-name"),
                         "url": profile_url(x.get("orcid-id", ""))}
                        for x in (r.get("expanded-result") or [])]}


def shape_affiliations(section: Any, kind: str) -> list[dict]:
    out = []
    for g in (_v(section, "affiliation-group") or []):
        for s in g.get("summaries", []):
            a = s.get(f"{kind}-summary") or next(iter(s.values()), {})
            out.append({"organization": _v(a, "organization", "name"), "role": a.get("role-title"),
                        "department": a.get("department-name"), "start": _date(a.get("start-date")),
                        "end": _date(a.get("end-date")), "city": _v(a, "organization", "address", "city"),
                        "country": _v(a, "organization", "address", "country"), "put_code": a.get("put-code")})
    return out


def shape_works(works: Any) -> list[dict]:
    out = []
    for g in (_v(works, "group") or []):
        w = (g.get("work-summary") or [{}])[0]
        out.append({"put_code": w.get("put-code"), "title": _v(w, "title", "title", "value"),
                    "type": w.get("type"), "year": _v(w, "publication-date", "year", "value"),
                    "journal": _v(w, "journal-title", "value"), "url": _v(w, "url", "value"),
                    "external_ids": _ext_ids(w.get("external-ids"))})
    return out


def shape_record(r: dict, max_works: int = 50) -> dict:
    p = r.get("person") or {}
    acts = r.get("activities-summary") or {}
    works = shape_works(acts.get("works"))
    orcid = _v(r, "orcid-identifier", "path")
    return {
        "orcid": orcid,
        "url": profile_url(orcid or ""),
        "name": {"given": _v(p, "name", "given-names", "value"), "family": _v(p, "name", "family-name", "value"),
                 "credit": _v(p, "name", "credit-name", "value")},
        "other_names": [o.get("content") for o in (_v(p, "other-names", "other-name") or [])],
        "biography": _v(p, "biography", "content"),
        "keywords": [k.get("content") for k in (_v(p, "keywords", "keyword") or [])],
        "websites": [{"name": u.get("url-name"), "url": _v(u, "url", "value")}
                     for u in (_v(p, "researcher-urls", "researcher-url") or [])],
        "external_identifiers": [{"type": e.get("external-id-type"), "value": e.get("external-id-value"),
                                  "url": _v(e, "external-id-url", "value")}
                                 for e in (_v(p, "external-identifiers", "external-identifier") or [])],
        "countries": [_v(a, "country", "value") for a in (_v(p, "addresses", "address") or [])],
        "employments": shape_affiliations(acts.get("employments"), "employment"),
        "educations": shape_affiliations(acts.get("educations"), "education"),
        "works_count": len(works),
        "works": works[:max_works],
        "fundings_count": len(_v(acts, "fundings", "group") or []),
        "peer_reviews_count": len(_v(acts, "peer-reviews", "group") or []),
        "last_modified": _v(r, "history", "last-modified-date", "value"),
    }


def shape_work(w: dict) -> dict:
    return {"put_code": w.get("put-code"), "title": _v(w, "title", "title", "value"),
            "subtitle": _v(w, "title", "subtitle", "value"), "type": w.get("type"),
            "publication_date": _date(w.get("publication-date")), "journal": _v(w, "journal-title", "value"),
            "short_description": w.get("short-description"), "url": _v(w, "url", "value"),
            "language": w.get("language-code"), "citation": w.get("citation"),
            "contributors": [{"name": _v(c, "credit-name", "value"), "orcid": _v(c, "contributor-orcid", "path"),
                              "role": _v(c, "contributor-attributes", "contributor-role")}
                             for c in (_v(w, "contributors", "contributor") or [])],
            "external_ids": _ext_ids(w.get("external-ids"))}
