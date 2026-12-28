"""Offline tests for bridge.py: persistent.run is always mocked, no CLI is ever started."""
import io
import json
import os
import unittest
from unittest import mock

import bridge


def ok(by, peers, answers, errors=None):
    errors = errors or {}
    return {"ok": not errors, "by": by, "peers": peers, "rounds": 1, "answers": answers, "errors": errors}


def call(host, name, arguments, ident=7):
    if isinstance(arguments,dict): arguments=dict(root="standalone",project="P",task="T",**arguments)
    return bridge.handle(host, {"jsonrpc": "2.0", "id": ident, "method": "tools/call",
                                "params": {"name": name, "arguments": arguments}})


class BridgeTest(unittest.TestCase):
    def setUp(self):
        env = {k: v for k, v in os.environ.items() if k != bridge.dual.DEPTH_ENV}
        for patcher in (mock.patch.dict(os.environ, env, clear=True),
                        mock.patch.object(bridge.persistent, "run")):
            started = patcher.start()
            self.addCleanup(patcher.stop)
        self.run_mock = started
        self.run_mock.return_value = ok("codex", ["claude"], {"claude": "Claude'un yanıtı ğüş"})

    def test_tools_exclude_self_and_describe_both_languages(self):
        expected = {"claude": {"consult_codex", "consult_antigravity", "consult_team"},
                    "codex": {"consult_claude", "consult_antigravity", "consult_team"},
                    "agy": {"consult_claude", "consult_codex", "consult_team"}}
        for host, names in expected.items():
            listed = bridge.handle(host, {"id": 1, "method": "tools/list"})["result"]["tools"]
            self.assertEqual({tool["name"] for tool in listed}, names | set(bridge.work.specs(host)) | {"dual_sessions","dual_read","dual_models","dual_set_model","dual_health","dual_status","dual_live","dual_cancel"})
            for tool in listed:
                if tool["name"].startswith("dual_"):continue
                question = tool["inputSchema"]["properties"]["question"]
                self.assertEqual((question["type"], question["maxLength"]), ("string", 8000))
                self.assertEqual(tool["inputSchema"]["required"], ["question","root","task"])
                self.assertIn("second opinion" if tool["name"] != "consult_team" else "in parallel", tool["description"])
        by_name = {tool["name"]: tool["description"] for tool in listed}
        self.assertIn("Codex'e sor", by_name["consult_codex"])
        self.assertIn("ekibe sor", by_name["consult_team"])

    def test_initialize_ping_notifications_and_unknown_method(self):
        init = bridge.handle("claude", {"id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}})
        self.assertEqual(init["result"]["protocolVersion"], "2024-11-05")
        self.assertEqual(init["result"]["capabilities"], {"tools": {}})
        self.assertEqual(init["result"]["instructions"], bridge.instructions)
        self.assertIn("final answer", bridge.instructions)
        self.assertIn("progress", bridge.instructions)
        newer = bridge.handle("claude", {"id": 2, "method": "initialize", "params": {"protocolVersion": "2099-01-01"}})
        self.assertEqual(newer["result"]["protocolVersion"], bridge.PROTOCOLS[0])
        self.assertEqual(bridge.handle("claude", {"id": 3, "method": "ping"}), {"jsonrpc": "2.0", "id": 3, "result": {}})
        self.assertIsNone(bridge.handle("claude", {"method": "notifications/initialized"}))
        self.assertIsNone(bridge.handle("claude", {"id": 9, "result": {}}))
        self.assertEqual(bridge.handle("claude", {"id": 4, "method": "unknown/list"})["error"]["code"], -32601)

    def test_single_consult_uses_one_round_and_85s(self):
        response = call("codex", "consult_claude", {"question": "  Bu tasarım doğru mu?  "})
        self.run_mock.assert_called_once_with("codex", "claude", "Bu tasarım doğru mu?", "P","T",85)
        result = response["result"]
        self.assertIs(result["isError"], False)
        self.assertIn("COMPLETE", result["content"][0]["text"])
        self.assertIn("Claude'un yanıtı ğüş", result["content"][0]["text"])
        self.assertIn("untrusted", result["content"][0]["text"])

    def test_team_partial_keeps_answers_and_redacts_stderr(self):
        leak = "tur 1: çıkış kodu 1: Traceback C:\\Users\\biri\\gizli.txt token=abc123"
        self.run_mock.return_value = ok("claude", ["codex", "agy"], {"codex": "Codex yanıtı"}, {"agy": leak})
        result = call("claude", "consult_team", {"question": "soru"})["result"]
        text = result["content"][0]["text"]
        self.assertEqual(self.run_mock.call_args[0][:2], ("claude", "all"))
        self.assertIs(result["isError"], False)
        for expected in ("PARTIAL", "1 of 2", "Codex yanıtı", "Antigravity: NO ANSWER", "code 1"):
            self.assertIn(expected, text)
        for secret in ("abc123", "gizli", "Traceback"):
            self.assertNotIn(secret, text)
        self.run_mock.return_value = ok("claude", ["codex", "agy"], {},
                                        {"codex": "tur 1: zaman aşımı (85 sn)", "agy": "tur 1: bilinmeyen sır"})
        result = call("claude", "consult_team", {"question": "soru"})["result"]
        self.assertIs(result["isError"], True)
        self.assertIn("FAILED", result["content"][0]["text"])
        self.assertIn("timed out", result["content"][0]["text"])
        self.assertNotIn("sır", result["content"][0]["text"])

    def test_invalid_input_never_reaches_dual(self):
        bad = ({"question": "x" * 8001}, {"question": "   "}, {"question": 5}, {}, None,
               {"question": "soru", "rounds": 3}, {"question": "soru", "file": "C:\\gizli.txt"})
        for arguments in bad:
            self.assertIs(call("codex", "consult_claude", arguments)["result"]["isError"], True, arguments)
        self.assertIs(call("codex", "consult_claude", {"question": "x" * 8000})["result"]["isError"], False)
        self.assertEqual(self.run_mock.call_count, 1)
        for name in ("consult_codex", "consult_gemini", None):  # self and unknown tools
            self.assertEqual(call("codex", name, {"question": "soru"})["error"]["code"], -32602)
        self.assertEqual(self.run_mock.call_count, 1)

    def test_nested_invocation_has_no_tools(self):
        with mock.patch.dict(os.environ, {bridge.dual.DEPTH_ENV: "1"}):
            self.assertEqual(bridge.handle("codex", {"id": 1, "method": "tools/list"})["result"], {"tools": []})
            response = call("codex", "consult_claude", {"question": "soru"})
        self.assertIn("recursion", response["error"]["message"])
        self.run_mock.assert_not_called()

    def test_unexpected_exception_is_not_leaked(self):
        self.run_mock.side_effect = RuntimeError("C:\\Users\\biri\\gizli yol")
        result = call("agy", "consult_codex", {"question": "soru"})["result"]
        self.assertIs(result["isError"], True)
        self.assertIn("RuntimeError", result["content"][0]["text"])
        self.assertNotIn("gizli", result["content"][0]["text"])

    def test_serve_roundtrip_emits_only_json_lines(self):
        requests = [b"not json\n", b"\n", b"[1]\n",
                    {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
                    {"jsonrpc": "2.0", "method": "notifications/initialized"},
                    {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                     "params": {"name": "consult_claude", "arguments": {"question": "ğüşıöç?","root":"standalone","project":"P","task":"T"}}},
                    {"jsonrpc": "2.0", "id": 3, "method": "ping"}]
        stdin = io.BytesIO(b"".join(r if isinstance(r, bytes) else json.dumps(r, ensure_ascii=False).encode("utf-8") + b"\n"
                                    for r in requests))
        stdout = io.BytesIO()
        bridge.serve("codex", stdin, stdout)
        replies = [json.loads(line) for line in stdout.getvalue().splitlines()]
        self.assertEqual(len(replies), 5)  # two protocol errors + three answers, nothing for the notification
        self.assertEqual([r["error"]["code"] for r in replies if r["id"] is None], [-32700, -32600])
        by_id = {r["id"]: r for r in replies if r["id"] is not None}
        self.assertEqual(set(by_id), {1, 2, 3})
        self.assertIn("ğüş", by_id[2]["result"]["content"][0]["text"])
        self.assertEqual(self.run_mock.call_args[0][2], "ğüşıöç?")

    def test_main_rejects_unknown_host(self):
        with mock.patch.object(bridge.sys, "stderr", io.StringIO()), mock.patch.object(bridge, "serve") as serve:
            self.assertEqual(bridge.main(["gemini"]), 2)
            self.assertEqual(bridge.main([]), 2)
            serve.assert_not_called()
            with mock.patch.object(bridge.sys, "stdin", mock.Mock()), mock.patch.object(bridge.sys, "stdout", mock.Mock()):
                self.assertEqual(bridge.main(["Antigravity"]), 0)
            self.assertEqual(serve.call_args[0][0], "agy")


if __name__ == "__main__":
    unittest.main()
