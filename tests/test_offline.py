"""Offline tests: no network, no credentials. Run: uv run --with mcp==2.3.0 python -m unittest discover -s tests"""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import orcid_client as oc  # noqa: E402


class IdTests(unittest.TestCase):
    def test_checksum(self):
        self.assertTrue(oc.checksum_ok("0000-0002-1825-0097"))   # ORCID's documented example
        self.assertTrue(oc.checksum_ok("0000-0002-1694-233X"))
        self.assertFalse(oc.checksum_ok("0000-0002-1825-0098"))

    def test_normalize_from_url(self):
        self.assertEqual(oc.normalize_id("https://orcid.org/0000-0002-1825-0097"), "0000-0002-1825-0097")
        with self.assertRaises(oc.OrcidError):
            oc.normalize_id("1234")


class ConfigTests(unittest.TestCase):
    def test_sandbox_hosts(self):
        with mock.patch.dict(os.environ, {"ORCID_SANDBOX": "1"}):
            self.assertEqual(oc.hosts()[1], "https://pub.sandbox.orcid.org")
        with mock.patch.dict(os.environ, {"ORCID_SANDBOX": ""}):
            self.assertEqual(oc.hosts()[0], "https://orcid.org")

    def test_placeholder_env_ignored(self):
        with mock.patch.dict(os.environ, {"ORCID_CLIENT_ID": "${ORCID_CLIENT_ID}"}), \
                mock.patch.object(oc, "_kc_read", return_value=None):
            self.assertIsNone(oc.client_id(required=False))

    def test_bad_client_id_rejected(self):
        with self.assertRaises(oc.OrcidError):
            oc.store_credentials("nope", "secret")


class ShapeTests(unittest.TestCase):
    def test_record(self):
        rec = {"orcid-identifier": {"path": "0000-0002-1825-0097"},
               "person": {"name": {"given-names": {"value": "Josiah"}, "family-name": {"value": "Carberry"}},
                          "keywords": {"keyword": [{"content": "psychoceramics"}]}},
               "activities-summary": {
                   "employments": {"affiliation-group": [{"summaries": [{"employment-summary": {
                       "organization": {"name": "Brown University", "address": {"city": "Providence",
                                                                                 "country": "US"}},
                       "role-title": "Professor", "start-date": {"year": {"value": "1999"}}}}]}]},
                   "works": {"group": [{"work-summary": [{"put-code": 7, "title": {"title": {"value": "Cracked"}},
                                                          "type": "journal-article",
                                                          "publication-date": {"year": {"value": "2001"}},
                                                          "external-ids": {"external-id": [
                                                              {"external-id-type": "doi",
                                                               "external-id-value": "10.1/x"}]}}]}]}}}
        s = oc.shape_record(rec)
        self.assertEqual(s["name"]["family"], "Carberry")
        self.assertEqual(s["employments"][0]["organization"], "Brown University")
        self.assertEqual(s["works"][0]["external_ids"][0]["value"], "10.1/x")
        self.assertEqual(s["works_count"], 1)

    def test_search(self):
        s = oc.shape_search({"num-found": 1, "expanded-result": [{"orcid-id": "0000-0002-1825-0097",
                                                                 "family-names": "Carberry"}]})
        self.assertEqual(s["results"][0]["url"].split("/")[-1], "0000-0002-1825-0097")


class ServerTests(unittest.TestCase):
    def test_validate_tool_offline(self):
        import orcid_mcp as srv
        self.assertTrue(srv.orcid_validate_id("orcid.org/0000-0002-1825-0097")["valid"])
        self.assertFalse(srv.orcid_validate_id("0000-0002-1825-0098")["valid"])

    def test_search_needs_input(self):
        import orcid_mcp as srv
        self.assertIn("error", srv.orcid_search())


if __name__ == "__main__":
    unittest.main()
