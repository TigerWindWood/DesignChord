"""Exercise the public source link helper without network access."""

import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch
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
        ):
            fetch.side_effect = error
            with self.subTest(error=error), self.assertRaisesRegex(ValueError, message):
                source_link.source_link("main")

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
