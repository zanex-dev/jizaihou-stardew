"""用本机临时回环服务和模拟的 CLI 测试推理，不启动模型或游戏。"""
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import tempfile
from threading import Thread
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import farm_models as models
from farm_models import MODELS
from farm_seats import ASSISTANTS


HELP = {"type": "object", "properties": {"choice": {"type": "string", "enum": ["接手", "婉拒"]},
                                         "text": {"type": "string"}},
        "required": ["choice", "text"], "additionalProperties": False}
ANSWER = {"choice": "接手", "text": "农场见"}
PLAN = {"say": "出发", "memory": "记得浇水", "actions": [{"tool": "inventory", "args": "{}"}]}


class ModelTest(unittest.TestCase):
    def setUp(self):
        self.root = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(tempfile, "tempdir", self.root))
        self.seats = {"p2": dict(backend="agy", model="agy-demo"),
                      "p3": dict(backend="codex", model="codex-demo"),
                      "p4": dict(backend="openai", model="local-demo", api_key_env="TRIO_PRIVATE")}
        self.enterContext(patch.object(models, "ASSISTANTS", self.seats))
        self.enterContext(patch.object(models, "MODELS", {s: cfg["model"] for s, cfg in self.seats.items()}))
        self.env = dict(TRIO_PRIVATE="simulated-key", OPENAI_API_KEY="a", GEMINI_API_KEY="b", GOOGLE_API_KEY="c",
                        CODEX_SANDBOX_TEST="x", CODEX_THREAD_TEST="x", LANG="zh")
        self.enterContext(patch.object(models.os, "environ", self.env))
        self.enterContext(patch.object(models.shutil, "which", return_value=None))
        self.run = self.enterContext(patch.object(models.subprocess, "run", side_effect=AssertionError("禁止启动进程")))

    def server(self):
        requests, replies = [], []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                requests.append((self.path, self.headers.get("Authorization"), payload))
                status, data = replies.pop(0) if replies else (500, {})
                self.send_response(status)
                if 300 <= status < 400:
                    self.send_header("Location", "/redirect")
                self.end_headers()
                self.wfile.write(json.dumps(data, ensure_ascii=False).encode())

            def do_GET(self):
                requests.append((self.path, self.headers.get("Authorization"), None))
                self.send_error(405)

            def log_message(self, *args):
                return

        service = self.enterContext(HTTPServer(("127.0.0.1", 0), Handler))
        thread = Thread(target=service.serve_forever, args=(0.01,), daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(service.shutdown)
        self.seats["p4"]["base_url"] = f"http://127.0.0.1:{service.server_port}/v1/"
        return requests, replies

    @staticmethod
    def reply(data):
        content = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False)
        return 200, {"choices": [{"message": {"content": content}}]}

    def test_declared_models_and_rules(self):
        self.assertEqual({s: c["model"] for s, c in ASSISTANTS.items()}, MODELS)
        self.assertNotIn("Codex", models.RULES)
        self.assertNotIn("Gemini", models.RULES)
        self.assertNotIn("左上", models.RULES)

    def test_cli_permissions_input_output_and_secret_isolation_follow_backend(self):
        def run(cmd, **options):
            self.assertEqual(options["env"], {"LANG": "zh"})
            self.assertNotIn("simulated-key", str(cmd))
            schema = Path(options["cwd"]) / "decision.json"
            self.assertEqual(json.loads(schema.read_text(encoding="utf8")), HELP)
            if cmd[0] == "agy.exe":
                self.assertEqual(json.loads(options["input"])["message"]["content"], "地点")
                self.assertIn("agy-demo", cmd)
                settings = json.loads(cmd[cmd.index("--settings")+1])
                self.assertIn("mcp(*)", settings["permissions"]["deny"])
                self.assertFalse(settings["allowNonWorkspaceAccess"])
                reply = json.dumps({"event": "init", "conversation_id": "session"}) + "\n"
                reply += json.dumps({"event": "result", "result": {"structured_output": ANSWER}})
            else:
                self.assertEqual(cmd[:2], ["codex.exe", "exec"])
                self.assertIn("codex-demo", cmd)
                self.assertIn("read-only", cmd)
                self.assertIn("--ignore-user-config", cmd)
                self.assertIn("shell_tool", cmd)
                self.assertEqual(options["input"].decode(), "地点")
                reply = json.dumps(ANSWER)
            return SimpleNamespace(returncode=0, stdout=reply.encode())

        self.run.side_effect = run
        self.assertEqual(models.ask("p2", "地点", HELP), (ANSWER, "session"))
        self.assertEqual(models.ask("p3", "地点", HELP), (ANSWER, ""))
        with self.assertRaises(ValueError):
            models.command("p4", "decision.json")
        for seat in ("p2", "p3"):
            self.seats["p4"] = self.seats[seat]
            models.MODELS["p4"] = self.seats[seat]["model"]
            self.seats[seat] = dict(backend="openai", model="demo", api_key_env="trio_private")
            self.assertEqual(models.ask("p4", "地点", HELP)[0], ANSWER)

    def test_api_bearer_and_no_key_local_per_seat(self):
        requests, replies = self.server()
        replies.extend([self.reply(ANSWER), self.reply(PLAN), self.reply(PLAN)])
        self.assertEqual(models.ask("p4", "求助地点", HELP), (ANSWER, ""))
        path, auth, body = requests[0]
        self.assertEqual((path, auth, body["model"]), ("/v1/chat/completions", "Bearer simulated-key", "local-demo"))
        self.assertFalse(body["stream"])
        self.assertEqual(body["response_format"], {"type": "json_object"})
        self.assertEqual(body["messages"][-1], dict(role="user", content="求助地点"))
        self.assertIn("choice", body["messages"][0]["content"])
        self.assertNotIn("simulated-key", str(body))
        self.env["TRIO_PRIVATE"] = "x"
        replies.insert(0, self.reply(ANSWER))
        self.assertEqual(models.ask("p4", "地点", HELP), (ANSWER, ""))
        for seat in ("p2", "p3"):
            self.seats[seat] = dict(backend="openai", model=seat, base_url=self.seats["p4"]["base_url"])
            models.MODELS[seat] = seat
            self.assertEqual(models.decide(seat, {"位置": "Farm"}), (PLAN, ""))
            self.assertEqual((requests[-1][1], requests[-1][2]["model"]), (None, seat))
        self.run.assert_not_called()

    def test_json_mode_fallback_once_and_fenced_response(self):
        requests, replies = self.server()
        fence = "```"
        for code in (400, 422):
            replies.extend([(code, {}), self.reply(f"{fence}json\n{json.dumps(ANSWER)}\n{fence}")])
            self.assertEqual(models.ask("p4", "地点", HELP), (ANSWER, ""))
            self.assertIn("response_format", requests[-2][2])
            self.assertNotIn("response_format", requests[-1][2])
        replies.extend([(400, {}), (400, {})])
        with self.assertRaisesRegex(RuntimeError, "400"):
            models.ask("p4", "地点", HELP)
        self.assertEqual(len(requests), 6)

    def test_no_redirect_no_error_body_no_missing_or_invalid_key(self):
        requests, replies = self.server()
        for code in (301, 302, 307, 308, 401, 500):
            replies.append((code, {"error": "simulated-key"}))
            with self.assertRaisesRegex(RuntimeError, str(code)) as exc:
                models.ask("p4", "地点", HELP)
            self.assertNotIn("simulated-key", str(exc.exception))
        for key in ("", "bad\nheader", None):
            if key is None:
                del self.env["TRIO_PRIVATE"]
            else:
                self.env["TRIO_PRIVATE"] = key
            with self.assertRaises((RuntimeError, ValueError)):
                models.ask("p4", "地点", HELP)
        self.assertEqual([r[0] for r in requests], ["/v1/chat/completions"] * 6)

    def test_api_rejects_malformed_help_before_it_can_be_published(self):
        _, replies = self.server()
        replies.extend([(200, {"choices": []}), (200, {"choices": [{"message": {"content": None}}]})])
        replies.append((200, {"choices": [{"finish_reason": "length", "message": {"content": json.dumps(ANSWER)}}]}))
        replies.extend(self.reply(v) for v in (
            "bad simulated-key", {"choice": "转交", "text": "x"}, dict(ANSWER, text=2),
            '{"choice":"婉拒","choice":"接手","text":"x"}',
            dict(ANSWER, text="simulated-key"), dict(ANSWER, actions=[]), {"choice": "接手"}, []))
        for _ in range(len(replies)):
            with self.assertRaises((RuntimeError, ValueError)) as exc:
                models.ask("p4", "地点", HELP)
            self.assertNotIn("simulated-key", str(exc.exception))

    def test_cli_and_api_share_strict_action_shape_checks(self):
        _, replies = self.server()
        invalid = [dict(PLAN, say=3), dict(PLAN, memory=None), dict(PLAN, other="extra"),
                   dict(PLAN, actions=None), dict(PLAN, actions=PLAN["actions"]*5), ANSWER]
        for action in (None, {"tool": "inventory"}, {"tool": 1, "args": "{}"},
                       {"tool": "", "args": "{}"}, {"tool": "inventory", "args": "{}", "extra": True},
                       *({"tool": "inventory", "args": a}
                         for a in ({}, "[]", "true", "bad", '{"x":NaN}', '{"x":1,"x":2}'))):
            invalid.append(dict(PLAN, actions=[action]))
        for plan in invalid:
            replies.append(self.reply(plan))
            self.run.side_effect = None
            self.run.return_value = SimpleNamespace(returncode=0, stdout=json.dumps(plan).encode())
            for seat in ("p3", "p4"):
                with self.subTest(seat=seat, plan=plan), self.assertRaises(ValueError):
                    models.decide(seat, {})
