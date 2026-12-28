"""Only mocked HTTPS connections are used here."""

import io
import sqlite3
import unittest
from unittest.mock import patch

from careerkit import discovery, evidence, feeds


INPUT = {"provider": "greenhouse", "organization": "example-orchard",
         "company": "Fictional Orchard", "approved": True}


class FeedTests(unittest.TestCase):
    def setUp(self):
        factory = patch.object(feeds.http.client, "HTTPSConnection")
        self.factory = factory.start()
        self.addCleanup(factory.stop)
        self.conn = self.factory.return_value
        self.response = self.conn.getresponse.return_value
        self.response.status = 200
        self.headers = {"Content-Type": "application/json; charset=utf-8"}
        self.response.getheader.side_effect = self.headers.get

    def read(self, data, **options):
        self.response.read1.side_effect = io.BytesIO(data).read1
        return feeds.fetch({**INPUT, **options})

    def test_local_import_and_no_private_data_sent(self):
        body = (b'{"jobs":[{"id":12,"title":"Designer","absolute_url":"https://example.org/12",'
                b'"content":"Design signs."}]}')
        self.headers["Content-Length"] = str(len(body))
        result = self.read(body)
        self.factory.assert_called_once_with("boards-api.greenhouse.io", timeout=feeds.SOCKET_TIMEOUT)
        self.conn.request.assert_called_once_with(
            "GET", "/v1/boards/example-orchard/jobs?content=true",
            headers={"Accept": "application/json", "User-Agent": "CareerKit"})
        self.conn.close.assert_called_once()
        self.assertEqual(set(result), {"data", "company", "provider"})
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        evidence.install(db)
        discovery.install(db)
        self.assertEqual(discovery.dispatch(db, "job.import", result)["count"], 1)

    def test_lever_route(self):
        result = self.read(b"[]", provider="lever", run_id="local-run", source="local-board")
        self.factory.assert_called_once_with("api.lever.co", timeout=feeds.SOCKET_TIMEOUT)
        self.assertEqual(self.conn.request.call_args.args, ("GET", "/v0/postings/example-orchard?mode=json"))
        self.assertEqual(result["run_id"], "local-run")
        self.assertEqual(result["data"], [])

    def test_guard_before_io(self):
        for options in [{"approved": 1}, {"approved": False}, {"provider": "other"},
                        {"organization": "https://example.org/"}, {"organization": "../board"},
                        {"organization": "x?token=q"}, {"organization": "x%2fy"},
                        {"url": "https://example.org"}, {"token": "unused"}, {"source": "x"}]:
            with self.subTest(options=options), self.assertRaises(ValueError):
                self.read(b"[]", **options)
        self.factory.assert_not_called()

    def test_no_redirect_or_retry(self):
        self.response.status = 302
        self.headers["Location"] = "https://example.org"
        with self.assertRaisesRegex(ValueError, "302"):
            self.read(b"")
        self.conn.request.assert_called_once()
        self.conn.close.assert_called_once()

    def test_malformed_truncated_and_oversized(self):
        for value in (b"not valid", b"[]", b'{"jobs":[],"meta":{"total":10}}'):
            with self.assertRaises(ValueError):
                self.read(value)
        with patch.object(feeds, "MAX_BYTES", 16), self.assertRaisesRegex(ValueError, "size limit"):
            self.read(b"x" * 17)
        self.headers["Content-Length"] = "500"
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            self.read(b'{"jobs":[]}')

    def test_timeout(self):
        self.conn.getresponse.side_effect = TimeoutError()
        with self.assertRaisesRegex(ValueError, "unavailable"):
            self.read(b"")
        self.conn.close.assert_called_once()
