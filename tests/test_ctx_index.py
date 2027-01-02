import tempfile
import unittest
from pathlib import Path

from research_agent_kit import ctx_index


class TestCtxIndex(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "test.db"
        self.conn = ctx_index.connect_db(self.db_path)

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_ingest_idempotent_and_query_english_and_cjk(self) -> None:
        sample = "\n".join(
            [
                "# Stage 1 Training Log",
                "Epoch 1/10 loss=0.412 lr=1e-4",
                "CUDA_OUT_OF_MEMORY at batch=64 on encoder_block_7",
                "Fallback to gradient accumulation steps=4 succeeded.",
                "# 中文排障记录",
                "实测发现批处理填充与注意力掩码不对齐导致精度突跌。",
                "修复后主指标恢复至 89.4%。",
            ]
        )
        r1 = ctx_index.ingest_content(self.conn, sample, source_key="train-log", kind="log", max_lines=4, overlap=1)
        self.assertEqual(r1["status"], "indexed")
        self.assertGreaterEqual(r1["chunks"], 2)
        self.assertTrue(any("CUDA_OUT_OF_MEMORY" in s for s in r1["signals"]))

        # Re-ingesting identical content should short-circuit
        r2 = ctx_index.ingest_content(self.conn, sample, source_key="train-log", kind="log", max_lines=4, overlap=1)
        self.assertEqual(r2["status"], "unchanged")

        # English snake_case + punctuation-heavy query must not raise FTS syntax errors
        q_en = ctx_index.query_chunks(self.conn, "CUDA_OUT_OF_MEMORY: encoder_block_7 (batch=64)")
        self.assertGreaterEqual(q_en["hit_count"], 1)
        self.assertIn("encoder_block_7", q_en["hits"][0]["content"])

        # Chinese substring BM25 recall
        q_zh = ctx_index.query_chunks(self.conn, "注意力掩码 精度突跌")
        self.assertGreaterEqual(q_zh["hit_count"], 1)
        self.assertIn("注意力掩码", q_zh["hits"][0]["content"])

    def test_session_notes_survive_and_recall(self) -> None:
        ctx_index.add_note(self.conn, "sess-42", "Frozen ViT-B/16 baseline reached 84.2% on split A.", tag="metric")
        ctx_index.add_note(self.conn, "sess-42", "修复了双栏表格溢出行距问题，总页数锁定在 6 页。", tag="layout")

        r1 = ctx_index.recall_notes(self.conn, "ViT baseline 84.2", session_id="sess-42")
        self.assertEqual(len(r1["hits"]), 1)
        self.assertEqual(r1["hits"][0]["tag"], "metric")

        r2 = ctx_index.recall_notes(self.conn, "双栏表格 6 页", session_id="sess-42")
        self.assertEqual(len(r2["hits"]), 1)
        self.assertEqual(r2["hits"][0]["tag"], "layout")

    def test_list_and_prune(self) -> None:
        ctx_index.ingest_content(self.conn, "hello world\nerror here\n", source_key="k1")
        ctx_index.ingest_content(self.conn, "second log\nall clear\n", source_key="k2")
        info = ctx_index.list_sources(self.conn)
        self.assertEqual(info["source_count"], 2)

        pr = ctx_index.prune_sources(self.conn, key="k1")
        self.assertEqual(pr["removed"], ["k1"])
        self.assertEqual(ctx_index.list_sources(self.conn)["source_count"], 1)

    def test_benchmark_runs_cleanly(self) -> None:
        res = ctx_index.run_benchmark(size_mb=0.1, queries=4)
        self.assertGreater(res["chunks"], 10)
        self.assertGreater(res["context_reduction_pct"], 95.0)

    def test_sensitive_path_guard_patterns(self) -> None:
        blocked = [
            Path("/tmp/.env"),
            Path("/tmp/.env.production"),
            Path("/home/user/.config/app/servers.env"),
            Path("/srv/dify/dify.env"),
            Path("/proj/.secrets/600-chain.env"),
            Path("/proj/.secrets/id_3588"),
            Path("/proj/.secrets/notes.txt"),
            Path("/home/user/.dsh/.credentials.yaml"),
            Path("/home/user/.ssh/id_ed25519"),
            Path("/home/user/.ssh/id_custom"),
            Path("/tmp/id_rsa"),
            Path("/tmp/api_token.txt"),
            Path("/tmp/oauth-tokens.json"),
            Path("/home/user/.config/opencode/opencode.json"),
            Path("/home/user/.codex/auth.json"),
            Path("/srv/meeting/session.key"),
            Path("/srv/tls/cert.pem"),
        ]
        for p in blocked:
            self.assertTrue(ctx_index.is_sensitive_path(p), f"Expected blocked: {p}")

        allowed = [
            Path("/tmp/train.log"),
            Path("/tmp/sample_build.log"),
            Path("/tmp/README.md"),
            Path("/tmp/metrics.json"),
            Path("/tmp/environment_notes.txt"),
        ]
        for p in allowed:
            self.assertFalse(ctx_index.is_sensitive_path(p), f"Unexpected block: {p}")

    def test_cli_ingest_refuses_sensitive_files_and_symlinks(self) -> None:
        import contextlib
        import io

        root = Path(self._tmp.name)
        for rel in (
            "servers.env",
            ".credentials.yaml",
            ".secrets/id_3588",
            "api_token.txt",
            "opencode.json",
            "session.key",
        ):
            target = root / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("SECRET_VALUE=do_not_index\n", encoding="utf-8")
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                rc = ctx_index.main(["--db", str(self.db_path), "ingest", str(target)])
            self.assertEqual(rc, 2, f"CLI ingest should refuse {rel}")
            self.assertIn("Refused to index", stderr.getvalue())

        # Symlink pointing to a secret file must also be refused
        secret_real = root / "dify.env"
        secret_real.write_text("DB_PASS=hidden\n", encoding="utf-8")
        symlink_log = root / "innocent.log"
        symlink_log.symlink_to(secret_real)
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            rc = ctx_index.main(["--db", str(self.db_path), "ingest", str(symlink_log)])
        self.assertEqual(rc, 2)
        self.assertIn("Refused to index", stderr.getvalue())
        self.assertEqual(ctx_index.list_sources(self.conn)["source_count"], 0)


if __name__ == "__main__":
    unittest.main()
