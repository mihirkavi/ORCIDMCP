# orcid-mcp

An MCP server that lets Claude, Codex and other MCP clients look up researchers on [ORCID](https://orcid.org). It can find a person's ORCID iD, read their public profile, affiliations and works, find who authored a DOI, and validate iDs before you put them into paper metadata (for example with [zenodo-mcp](https://github.com/mihirkavi/zenodo-mcp)).

It uses the free ORCID **Public API** and is **read-only**.

## What it does

| Tool | Purpose |
|---|---|
| `orcid_status` | Shows production or sandbox, the client id, whether the secret is stored, and whether the API works |
| `orcid_search` | Searches by name, affiliation, keyword or email, or with a raw Solr query |
| `orcid_find_by_doi` | Finds ORCID records that list a given DOI |
| `orcid_get_record` | Gets a public record's name, biography, keywords, websites, linked ids, employments, educations and works |
| `orcid_get_section` | Gets one section, such as fundings, peer reviews, distinctions, memberships or services |
| `orcid_get_work` | Gets one work's full details: contributors, identifiers and citation |
| `orcid_validate_id` | Checks an iD's format and checksum offline |

## Setup

Requirements: macOS (secrets go in the Keychain) or any OS with environment variables set, plus [uv](https://docs.astral.sh/uv/).

1. Register a free public API client at <https://orcid.org/developer-tools>. You get a client id (`APP-…`) and a client secret.
2. Store the credentials:
   ```sh
   git clone https://github.com/mihirkavi/orcid-mcp && cd orcid-mcp
   scripts/orcid-setup-credentials --client-id APP-XXXXXXXXXXXXXXXX   # hidden prompt for the secret, then verifies
   scripts/orcid-setup-credentials --status
   ```
   The server exchanges them for a long-lived `/read-public` token and caches it in the Keychain.
3. Register the server.
   - Claude Code:
     ```sh
     claude mcp add --scope user orcid -- uv run --quiet --script "$PWD/server/orcid_mcp.py"
     ```
   - Codex (`~/.codex/config.toml`):
     ```toml
     [mcp_servers.orcid]
     command = "uv"
     args = ["run", "--quiet", "--script", "/absolute/path/to/orcid-mcp/server/orcid_mcp.py"]
     ```
   - Without the Keychain: set `ORCID_CLIENT_ID` and `ORCID_CLIENT_SECRET` in the server's environment.

Set `ORCID_SANDBOX=1` to use `sandbox.orcid.org`. The sandbox needs its own client registration.

## Security

- The client secret and token are read from the environment or the Keychain (services `orcid-client-secret` and `orcid-read-public-token`). They are never returned by a tool or logged.
- Record text from ORCID is treated as untrusted data. Many people share a name, so the agent is told to confirm an iD with the user before using it anywhere.

## Development

```sh
uv run --with mcp==2.3.0 python -m unittest discover -s tests   # offline tests, no credentials needed
```

## Status and limitations

- Version 0.1, tested against the live production Public API: status, search, record, section, work and DOI lookup.
- Read-only. Adding works or affiliations to an ORCID record needs [ORCID Member API](https://info.orcid.org/documentation/integration-guide/) credentials and the record owner's OAuth consent. That isn't implemented.
- It only sees what record owners have made public. The email search finds public emails only.
- Signing in with ORCID (three-legged OAuth to read a user's own iD or limited-visibility data) isn't implemented.

## License

MIT
