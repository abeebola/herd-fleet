#!/usr/bin/env python3
"""herd telegram: notify sink and 2-way poller. All network I/O is faked;
no test touches api.telegram.org."""
import contextlib
import hashlib
import io
import json
import os
from unittest import mock

from test_worktree_profile_and_land import HerdBase


class FakeResp:
    def __init__(self, payload):
        self._payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return json.dumps(self._payload).encode()


def update(uid, chat, text):
    return {"update_id": uid,
            "message": {"chat": {"id": chat}, "text": text}}


class TelegramTests(HerdBase):
    CHAT = "12345"

    def setUp(self):
        super().setUp()
        self.herd.CLI_SESSION = None
        self.agents = {}
        self.posts = []
        self.get_updates_calls = []
        self.updates = []
        self.fail_peeks = 0
        self.get_updates_api_error = False
        # Seed a known offset so tests exercise advance, not fresh start
        # (fresh start has its own test below).
        self.key = hashlib.sha1(b"test-token").hexdigest()
        self.herd.telegram_save_offset(self.key, 7)

        def fake_herdr(*args):
            if args[:2] == ("agent", "list"):
                return 0, {"result": {"agents": list(self.agents.values())}}
            if args[:2] == ("agent", "prompt"):
                self.posts.append(args[2:])
                return 0, {}
            return 0, {}

        def fake_urlopen(req, timeout=None):
            url = req.full_url
            payload = json.loads(req.data.decode())
            if url.endswith("/sendMessage"):
                self.posts.append(("sendMessage", payload))
                return FakeResp({"ok": True, "result": {}})
            if url.endswith("/getUpdates"):
                self.get_updates_calls.append(payload)
                if self.get_updates_api_error:
                    return FakeResp({"ok": False, "error_code": 401,
                                     "description": "Unauthorized"})
                if payload.get("offset") == -1:
                    if self.fail_peeks > 0:
                        self.fail_peeks -= 1
                        raise OSError("down")
                    # Fresh-start peek: the newest update only.
                    cand = [u for u in self.updates
                            if isinstance(u.get("update_id"), int)]
                    if not cand:
                        return FakeResp({"ok": True, "result": []})
                    newest = max(cand, key=lambda u: u["update_id"])
                    return FakeResp({"ok": True, "result": [newest]})
                off = payload.get("offset", 0)
                return FakeResp({"ok": True, "result": [
                    u for u in self.updates
                    if isinstance(u.get("update_id"), int)
                    and u["update_id"] >= off]})
            raise AssertionError(f"unexpected telegram URL {url}")

        for name, replacement in [
            ("herdr", fake_herdr),
        ]:
            patcher = mock.patch.object(self.herd, name, replacement)
            patcher.start()
            self.addCleanup(patcher.stop)
        urlopen = mock.patch("urllib.request.urlopen",
                             side_effect=fake_urlopen)
        urlopen.start()
        self.addCleanup(urlopen.stop)

    def run_verb(self, argv, env=None):
        out, err = io.StringIO(), io.StringIO()
        code = 0
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                if argv and argv[0] == "notify-test":
                    self.herd.cmd_notify(argv[1:])
                else:
                    self.herd.cmd_telegram(argv)
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), err.getvalue()

    def with_env(self):
        return mock.patch.dict(os.environ,
                               {"HERD_TELEGRAM_BOT_TOKEN": "test-token",
                                "HERD_TELEGRAM_CHAT_ID": self.CHAT},
                               clear=False)

    def sends_to(self, chat):
        return [p for kind, p in self.posts
                if kind == "sendMessage"
                and str(p.get("chat_id")) == str(chat)]

    def test_notify_sends_telegram(self):
        with self.with_env():
            code, out, err = self.run_verb(["notify-test", "hi",
                                            "--body", "there"])
        self.assertEqual(code, 0, err)
        self.assertTrue(json.loads(out)["ok"])
        sent = self.sends_to(self.CHAT)
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent[0]["text"], "hi\nthere")

    def test_notify_without_config_skips_telegram(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("HERD_TELEGRAM_BOT_TOKEN", None)
            os.environ.pop("HERD_TELEGRAM_CHAT_ID", None)
            code, out, err = self.run_verb(["notify-test", "hi"])
        self.assertEqual(code, 0, err)
        self.assertTrue(json.loads(out)["ok"])
        self.assertEqual(self.sends_to(self.CHAT), [])

    def test_notify_failure_keeps_command_green(self):
        with self.with_env(), \
                mock.patch("urllib.request.urlopen",
                           side_effect=OSError("down")):
            code, out, err = self.run_verb(["notify-test", "hi"])
        self.assertEqual(code, 0, err)
        self.assertTrue(json.loads(out)["ok"])
        self.assertIn("telegram notify failed", err)

    def test_telegram_needs_config(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("HERD_TELEGRAM_BOT_TOKEN", None)
            os.environ.pop("HERD_TELEGRAM_CHAT_ID", None)
            code, _, err = self.run_verb(["--once"])
        self.assertEqual(code, 1)
        self.assertIn("BotFather", err)

    def test_telegram_help(self):
        self.updates = [update(7, int(self.CHAT), "/help")]
        with self.with_env():
            code, out, err = self.run_verb(["--once"])
        self.assertEqual(code, 0, err)
        result = json.loads(out)
        self.assertEqual((result["updates"], result["replies"]), (1, 1))
        self.assertIn("/status", self.sends_to(self.CHAT)[0]["text"])

    def test_telegram_status(self):
        self.agents["w1"] = {"name": "w1", "agent": "muse",
                             "agent_status": "working"}
        self.updates = [update(7, int(self.CHAT), "/status")]
        with self.with_env():
            code, out, err = self.run_verb(["--once"])
        self.assertEqual(code, 0, err)
        self.assertIn("ship_mode", self.sends_to(self.CHAT)[0]["text"])

    def test_telegram_send_routes_to_lane(self):
        self.updates = [update(7, int(self.CHAT), "/send laneX go now")]
        with self.with_env():
            code, out, err = self.run_verb(["--once"])
        self.assertEqual(code, 0, err)
        self.assertIn(("laneX", "go now"), self.posts)
        self.assertIn("sent to laneX",
                      self.sends_to(self.CHAT)[0]["text"])

    def test_telegram_ignores_foreign_chat(self):
        self.updates = [update(7, 999, "/status"),
                        update(8, int(self.CHAT), "/help")]
        with self.with_env():
            code, out, err = self.run_verb(["--once"])
        self.assertEqual(code, 0, err)
        result = json.loads(out)
        self.assertEqual(result["updates"], 1)
        self.assertEqual(self.sends_to("999"), [])

    def test_telegram_bare_text_goes_to_ops(self):
        name = self.herd.ops_agent_name()
        self.agents[name] = {"name": name, "agent": "muse"}
        self.updates = [update(7, int(self.CHAT), "hello orchestrator")]
        with self.with_env():
            code, out, err = self.run_verb(["--once"])
        self.assertEqual(code, 0, err)
        self.assertIn((name, "hello orchestrator"), self.posts)
        self.assertIn("sent to orchestrator",
                      self.sends_to(self.CHAT)[0]["text"])

    def test_telegram_bare_text_without_ops(self):
        self.updates = [update(7, int(self.CHAT), "hello?")]
        with self.with_env():
            code, out, err = self.run_verb(["--once"])
        self.assertEqual(code, 0, err)
        self.assertIn("run herd ops first",
                      self.sends_to(self.CHAT)[0]["text"])

    def test_telegram_unknown_command_gets_help(self):
        self.updates = [update(7, int(self.CHAT), "/frobnicate x")]
        with self.with_env():
            code, out, err = self.run_verb(["--once"])
        self.assertEqual(code, 0, err)
        self.assertIn("/status", self.sends_to(self.CHAT)[0]["text"])

    def test_telegram_offset_persists_across_runs(self):
        self.updates = [update(7, int(self.CHAT), "/help")]
        with self.with_env():
            code, out1, err = self.run_verb(["--once"])
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out1)["replies"], 1)
        self.updates = [update(8, int(self.CHAT), "/help")]
        with self.with_env():
            code, out2, err = self.run_verb(["--once"])
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out2)["replies"], 1)
        # The second run polled from the first run's saved offset, and the
        # first run's update was not replayed.
        offsets = [c["offset"] for c in self.get_updates_calls
                   if "offset" in c]
        self.assertIn(8, offsets)
        self.assertEqual(self.herd.telegram_load_offset(self.key), 9)
        mode = os.stat(self.herd.telegram_offset_path()).st_mode & 0o777
        self.assertEqual(mode, 0o600)

    def test_telegram_fresh_start_confirms_newest_without_routing(self):
        os.remove(self.herd.telegram_offset_path())
        self.updates = [update(9, int(self.CHAT), "/help")]
        with self.with_env():
            code, out, err = self.run_verb(["--once"])
        self.assertEqual(code, 0, err)
        # The peeked newest update is confirmed, never routed.
        result = json.loads(out)
        self.assertEqual((result["updates"], result["replies"]), (0, 0))
        peeks = [c for c in self.get_updates_calls if c.get("offset") == -1]
        self.assertEqual(len(peeks), 1)
        self.assertEqual(self.herd.telegram_load_offset(self.key), 10)
        # The next command after the drop is routed normally.
        self.updates = [update(10, int(self.CHAT), "/help")]
        with self.with_env():
            code, out, err = self.run_verb(["--once"])
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["replies"], 1)

    def test_telegram_peek_retries_network_error(self):
        os.remove(self.herd.telegram_offset_path())
        self.fail_peeks = 1
        self.updates = [update(9, int(self.CHAT), "/help"),
                        update(10, int(self.CHAT), "/help")]
        with self.with_env(), mock.patch("time.sleep") as asleep:
            code, out, err = self.run_verb(["--once"])
        self.assertEqual(code, 0, err)
        peeks = [c for c in self.get_updates_calls if c.get("offset") == -1]
        self.assertEqual(len(peeks), 2)
        asleep.assert_called_once_with(5)
        self.assertIn("retrying", err)
        self.assertEqual(self.herd.telegram_load_offset(self.key), 11)

    def test_telegram_peek_api_error_dies(self):
        os.remove(self.herd.telegram_offset_path())
        self.get_updates_api_error = True
        with self.with_env():
            code, _, err = self.run_verb(["--once"])
        self.assertEqual(code, 1)
        self.assertIn("telegram getUpdates failed", err)

    def test_telegram_negative_timeout_dies(self):
        with self.with_env():
            code, _, err = self.run_verb(["--timeout", "-5"])
        self.assertEqual(code, 1)
        self.assertIn("--timeout", err)

    def test_telegram_offset_save_failure_dies(self):
        self.updates = [update(7, int(self.CHAT), "/help")]
        with self.with_env(), \
                mock.patch.object(self.herd, "telegram_save_offset",
                                  side_effect=OSError("disk full")):
            code, _, err = self.run_verb(["--once"])
        self.assertEqual(code, 1)
        self.assertIn("offset save failed", err)


if __name__ == "__main__":
    import unittest
    unittest.main()
