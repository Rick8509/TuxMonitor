# SPDX-License-Identifier: GPL-3.0-or-later
"""The new version notice: comparing versions, GitHub's answers (from a small
server on this computer), and when the notice shows."""

import http.server
import json
import socket
import threading
import unittest

from tuxmonitor import updates


class VersionTest(unittest.TestCase):
    def test_compare(self):
        newer = updates.is_newer
        self.assertTrue(newer("0.1.3", "0.1.2"))
        self.assertTrue(newer("v0.2.0", "0.1.9"))
        self.assertTrue(newer("0.10.0", "0.9.0"))
        self.assertTrue(newer("1.0.0", "0.99.99"))
        self.assertFalse(newer("0.1.2", "0.1.2"))
        self.assertFalse(newer("0.1.1", "0.1.2"))
        # Test builds are made before their version comes out.
        self.assertTrue(newer("0.1.3", "0.1.3~test.20261219.000409"))
        self.assertFalse(newer("0.1.2", "0.1.3~test.20261219.000409"))
        # Nonsense never says "new version".
        self.assertFalse(newer("latest", "0.1.2"))
        self.assertFalse(newer("0.1.3", "unknown"))
        self.assertFalse(newer("0.1.3-beta", "0.1.2"))


class Answer(http.server.BaseHTTPRequestHandler):
    """Answers like GitHub, with what the test put in ``server.reply``."""

    def do_GET(self):
        self.server.agent = self.headers.get("User-Agent")
        code, body = self.server.reply
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body if isinstance(body, bytes) else json.dumps(body).encode())

    def log_message(self, *args):
        pass


class GitHubTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = http.server.HTTPServer(("127.0.0.1", 0), Answer)
        cls.url = f"http://127.0.0.1:{cls.server.server_port}/latest"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def ask(self, code, body):
        self.server.reply = (code, body)
        return updates.latest_release("0.1.2", self.url, timeout=5)

    def test_latest(self):
        page = "https://github.com/Rick8509/TuxMonitor/releases/tag/v0.1.3"
        release = self.ask(200, {"tag_name": "v0.1.3", "html_url": page, "draft": False})
        self.assertEqual(release, updates.Release("0.1.3", page))
        self.assertEqual(self.server.agent, "TuxMonitor/0.1.2")  # nothing else about you is sent

    def test_page_elsewhere_is_not_opened(self):
        release = self.ask(200, {"tag_name": "v0.1.3", "html_url": "https://example.com/get-it"})
        self.assertEqual(release.url, "https://github.com/Rick8509/TuxMonitor/releases/tag/v0.1.3")

    def test_problems(self):
        for code, body, words in (
            (404, {"message": "Not Found"}, "No TuxMonitor release is published yet."),
            (403, {"message": "rate limit"}, "GitHub asked to wait a bit. Try again later."),
            (500, {}, "Couldn't check for a new version (GitHub answered 500)."),
            (200, b"<html>", "GitHub's answer wasn't understood."),
            (200, {"tag_name": "nightly"}, "GitHub's answer wasn't understood."),
            (200, ["not", "a", "release"], "GitHub's answer wasn't understood."),
        ):
            with self.subTest(code=code, body=body):
                with self.assertRaises(updates.UpdateError) as e:
                    self.ask(code, body)
                self.assertEqual(str(e.exception), words)

    def test_offline(self):
        with socket.socket() as s:  # a port nothing listens on
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        with self.assertRaises(updates.UpdateError) as e:
            updates.latest_release("0.1.2", f"http://127.0.0.1:{port}/latest", timeout=5)
        self.assertEqual(str(e.exception), "Couldn't reach GitHub. Are you online?")


class NoticeTest(unittest.TestCase):
    def checker(self, config, version="0.1.2"):
        self.saved = self.changed = 0

        def save():
            self.saved += 1

        def changed():
            self.changed += 1

        return updates.Checker(config, save, changed, version=version)

    def test_notice(self):
        page = "https://github.com/Rick8509/TuxMonitor/releases/tag/v0.1.3"
        config = {"update_latest": "0.1.3", "update_url": page}
        c = self.checker(config)
        self.assertEqual(c.notice(), updates.Release("0.1.3", page))
        # ✕ hides it for this version only
        c.dismiss()
        self.assertIsNone(c.notice())
        self.assertEqual((config["update_dismissed"], self.saved, self.changed), ("0.1.3", 1, 1))
        config.update(update_latest="0.1.4")
        self.assertEqual(c.notice().version, "0.1.4")
        # Turned off: no notice, no checks
        c.set_enabled(False)
        self.assertIsNone(c.notice())
        self.assertFalse(c.due())
        # Only TuxMonitor's own release pages are opened.
        self.assertIsNone(self.checker({"update_latest": "0.1.4", "update_url": "https://example.com/"}).notice())
        # After updating, the notice goes away by itself.
        self.assertIsNone(self.checker({"update_latest": "0.1.4", "update_url": page}, version="0.1.4").notice())

    def test_once_a_day(self):
        c = self.checker({})
        self.assertTrue(c.due(now=1_000_000))  # never checked
        c.config["update_checked"] = 1_000_000
        self.assertFalse(c.due(now=1_000_000 + updates.DAY - 60))
        self.assertTrue(c.due(now=1_000_000 + updates.DAY))
        c.config["update_checked"] = "garbage"
        self.assertTrue(c.due(now=1_000_000))

    def test_answer_is_kept(self):
        config = {}
        c = self.checker(config)
        reports = []
        c._done(updates.Release("0.1.3", "https://github.com/Rick8509/TuxMonitor/releases/tag/v0.1.3"), None,
                lambda r, e: reports.append((r.version, e)))
        self.assertEqual((config["update_latest"], reports), ("0.1.3", [("0.1.3", None)]))
        self.assertFalse(c.due())
        # A failed check keeps the last answer and tries again later.
        c._done(None, "Couldn't reach GitHub. Are you online?", lambda r, e: reports.append((r, e)))
        self.assertEqual((config["update_latest"], reports[-1]), ("0.1.3", (None, "Couldn't reach GitHub. Are you online?")))


if __name__ == "__main__":
    unittest.main()
