"""Exercise the public source link helper without network access."""

import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from http.client import BadStatusLine, HTTPResponse
from unittest.mock import Mock, patch
from urllib.error import HTTPError, URLError

from scripts import source_link

SHA = "4aeb72c833e51508614b4ddc6165d5d2e073d814"


@patch("scripts.source_link.urlopen")
class SourceLinkTests(unittest.TestCase):
    def test_branch_is_escaped_and_resolved_once(self, fetch):
        fetch.return_value = io.BytesIO(json.dumps({"sha": SHA}).encode())
        result = source_link.source_link("feature/docs#2")
        self.assertEqual(result, f"https://github.com/TigerWindWood/DesignChord/tree/{SHA}")
        fetch.assert_called_once()
        request = fetch.call_args.args[0]
        self.assertEqual(
            request.full_url,
            "https://api.github.com/repos/TigerWindWood/DesignChord/commits/feature%2Fdocs%232",
        )
        self.assertGreater(fetch.call_args.kwargs["timeout"], 0)

    def test_offline_cli_prints_a_canonical_link_without_a_request(self, fetch):
        out, err = io.StringIO(), io.StringIO()
        with (
            patch("sys.argv", ["source_link.py", "--offline", SHA.upper()]),
            redirect_stdout(out),
            redirect_stderr(err),
        ):
            source_link.main()
        expected = f"https://github.com/TigerWindWood/DesignChord/tree/{SHA}\n"
        self.assertEqual(out.getvalue(), expected)
        self.assertEqual(err.getvalue(), "")
        fetch.assert_not_called()

    def test_offline_mode_never_guesses_a_revision(self, fetch):
        for ref in ("", "HEAD", "main", "v1.0", SHA[:10], SHA + "0", "g" * 40, SHA + "\n"):
            with self.subTest(ref=ref), self.assertRaisesRegex(ValueError, "40-character"):
                source_link.source_link(ref, offline=True)
        fetch.assert_not_called()

    def test_online_mode_checks_even_full_commit_ids(self, fetch):
        fetch.side_effect = HTTPError("", 404, "", {}, None)
        with self.assertRaisesRegex(ValueError, "Could not resolve"):
            source_link.source_link(SHA)
        fetch.assert_called_once()

    def test_invalid_ref_stays_local(self, fetch):
        for ref in ("", " ", ".", ".."):
            with self.subTest(ref=ref), self.assertRaises(ValueError):
                source_link.source_link(ref)
        fetch.assert_not_called()

    def test_reject_incomplete_responses(self, fetch):
        for data in (b"not JSON", b"[]", b"{}", b'{"sha": "main"}', b'{"sha": 123}'):
            fetch.return_value = io.BytesIO(data)
            with self.subTest(data=data), self.assertRaises(ValueError):
                source_link.source_link("main")

    def test_network_errors(self, fetch):
        for error, message in (
            (HTTPError("", 404, "", {}, None), "Could not resolve"),
            (HTTPError("", 429, "", {}, None), "rate-limited"),
            (URLError("offline"), "Could not reach"),
            (TimeoutError(), "Could not reach"),
            (BadStatusLine("invalid"), "Invalid or incomplete HTTP response"),
        ):
            fetch.side_effect = error
            with self.subTest(error=error), self.assertRaisesRegex(ValueError, message):
                source_link.source_link("main")

    def test_cli_reports_truncated_response_without_emitting_a_link(self, fetch):
        sock = Mock()
        sock.makefile.return_value = io.BytesIO(
            b'HTTP/1.1 200 OK\r\nContent-Length: 56\r\n\r\n{"sha":"123'
        )
        response = HTTPResponse(sock)
        response.begin()
        fetch.return_value = response

        out, err = io.StringIO(), io.StringIO()
        with (
            patch("sys.argv", ["source_link.py", "main"]),
            redirect_stdout(out),
            redirect_stderr(err),
            self.assertRaises(SystemExit) as exit_info,
        ):
            source_link.main()
        self.assertEqual(exit_info.exception.code, 2)
        self.assertEqual(out.getvalue(), "")
        self.assertIn("incomplete HTTP response from GitHub", err.getvalue())

    def test_cli_emits_only_a_link_on_success(self, fetch):
        fetch.return_value = io.BytesIO(json.dumps({"sha": SHA}).encode())
        out, err = io.StringIO(), io.StringIO()
        with (
            patch("sys.argv", ["source_link.py", SHA[:10]]),
            redirect_stdout(out),
            redirect_stderr(err),
        ):
            source_link.main()
        expected = f"https://github.com/TigerWindWood/DesignChord/tree/{SHA}"
        self.assertEqual(out.getvalue(), expected + "\n")
        self.assertEqual(err.getvalue(), "")
