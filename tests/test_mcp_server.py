import io
import json
import tempfile
import unittest
from pathlib import Path

from research_agent_kit import mcp_server


class TestMcpServer(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.db = self.root / "mcp.db"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _run_session(self, requests: list[dict], framed: bool = False) -> list[dict]:
        buf = io.BytesIO()
        for req in requests:
            raw = json.dumps(req, ensure_ascii=False).encode("utf-8")
            if framed:
                buf.write(f"Content-Length: {len(raw)}\r\n\r\n".encode("ascii") + raw)
            else:
                buf.write(raw + b"\n")
        buf.seek(0)
        out = io.BytesIO()
        mcp_server.serve_stdio(self.db, in_stream=buf, out_stream=out)
        out.seek(0)
        responses: list[dict] = []
        while True:
            msg, _ = mcp_server.read_message(out)
            if msg is None:
                break
            responses.append(msg)
        return responses

    def test_stdio_jsonl_lifecycle_and_tools(self) -> None:
        log_file = self.root / "train.log"
        log_file.write_text("epoch 1 ok\nERROR: CUDA_OUT_OF_MEMORY on layer 9\n显存溢出排查完成\n", encoding="utf-8")

        resps = self._run_session(
            [
                {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
                {"jsonrpc": "2.0", "method": "notifications/initialized"},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {"name": "ctx_ingest_file", "arguments": {"path": str(log_file), "key": "train"}},
                },
                {
                    "jsonrpc": "2.0",
                    "id": 4,
                    "method": "tools/call",
                    "params": {"name": "ctx_query", "arguments": {"query": "CUDA_OUT_OF_MEMORY 显存", "source": "train"}},
                },
                {
                    "jsonrpc": "2.0",
                    "id": 5,
                    "method": "tools/call",
                    "params": {"name": "ctx_note", "arguments": {"text": "Locked seed=42 accuracy=91.4%", "session": "s1", "tag": "metric"}},
                },
                {
                    "jsonrpc": "2.0",
                    "id": 6,
                    "method": "tools/call",
                    "params": {"name": "ctx_recall", "arguments": {"query": "91.4 seed", "session": "s1"}},
                },
            ],
            framed=False,
        )
        # Notification produces no response -> 6 responses for ids 1..6
        self.assertEqual([r["id"] for r in resps], [1, 2, 3, 4, 5, 6])
        self.assertEqual(resps[0]["result"]["protocolVersion"], "2024-11-05")
        tool_names = {t["name"] for t in resps[1]["result"]["tools"]}
        self.assertIn("ctx_ingest_file", tool_names)
        self.assertIn("ctx_query", tool_names)
        self.assertFalse(resps[2]["result"]["isError"])

        q_payload = json.loads(resps[3]["result"]["content"][0]["text"])
        self.assertGreaterEqual(q_payload["hit_count"], 1)
        self.assertIn("CUDA_OUT_OF_MEMORY", q_payload["hits"][0]["content"])

        r_payload = json.loads(resps[5]["result"]["content"][0]["text"])
        self.assertEqual(len(r_payload["hits"]), 1)
        self.assertIn("91.4%", r_payload["hits"][0]["content"])

    def test_content_length_framing_and_secret_guard(self) -> None:
        env_file = self.root / ".env"
        env_file.write_text("API_KEY=super_secret_value\n", encoding="utf-8")

        resps = self._run_session(
            [
                {"jsonrpc": "2.0", "id": 10, "method": "ping"},
                {
                    "jsonrpc": "2.0",
                    "id": 11,
                    "method": "tools/call",
                    "params": {"name": "ctx_ingest_file", "arguments": {"path": str(env_file)}},
                },
            ],
            framed=True,
        )
        self.assertEqual(resps[0]["result"], {})
        self.assertTrue(resps[1]["result"]["isError"])
        self.assertIn("Refused to index", resps[1]["result"]["content"][0]["text"])

    def test_secret_guard_blocks_extended_credential_patterns(self) -> None:
        rels = [
            "servers.env",
            "dify.env",
            ".credentials.yaml",
            ".secrets/id_3588",
            ".ssh/id_custom",
            "github_token.txt",
            "opencode.json",
            "auth.json",
            "session.key",
            "tls.pem",
        ]
        reqs = []
        for idx, rel in enumerate(rels, 1):
            p = self.root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("TOP_SECRET=1\n", encoding="utf-8")
            reqs.append(
                {
                    "jsonrpc": "2.0",
                    "id": idx,
                    "method": "tools/call",
                    "params": {"name": "ctx_ingest_file", "arguments": {"path": str(p)}},
                }
            )
        resps = self._run_session(reqs, framed=False)
        for rel, resp in zip(rels, resps):
            self.assertTrue(resp["result"]["isError"], f"MCP should block {rel}")
            self.assertIn("Refused to index", resp["result"]["content"][0]["text"])


if __name__ == "__main__":
    unittest.main()
