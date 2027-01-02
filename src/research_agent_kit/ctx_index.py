#!/usr/bin/env python3
"""ctx-index — Zero-Dependency SQLite FTS5 Context Slimmer for AI Agents.

Keeps verbose command logs, test traces, and scraped documents outside the LLM
context window by chunking and indexing them into a local SQLite FTS5 + BM25
database (Python 3.10+ standard library only; zero shell execution, zero
credential passthrough, zero telemetry).

Schema is intentionally standard SQLite3 (PRAGMA user_version = 1) so the CLI
engine can be swapped for a Rust/rusqlite binary later without migrating data.

Subcommands:
    ingest   Chunk & index a file or stdin ('-'); print only a compact summary
    query    BM25 full-text search across indexed sources (CJK + English aware)
    note     Save a structured session note to survive /compact context resets
    recall   Search saved session notes with BM25 ranking
    list     List indexed sources and storage statistics
    prune    Remove stale sources by age or explicit key
    bench    Run a local self-contained FTS5 ingestion & BM25 latency benchmark
"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
import re
import sqlite3
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

DEFAULT_DB = Path(os.environ.get("CTX_INDEX_DB", Path.home() / ".cache/research-agent-kit/ctx_index.db"))
SCHEMA_VERSION = 1

HEADING_RE = re.compile(r"^(#{1,6}\s+.+|={3,}\s*[^=]+={3,}|-{3,}\s*[^-]+-{3,}|\[[A-Z0-9_.-]{2,}\].*)$")
SIGNAL_LINE_RE = re.compile(
    r"(?:ERROR|FATAL|CRITICAL|FAIL(?:ED)?|Traceback|Exception|AssertionError|Overfull \\hbox|OOM|OUT[_ ]OF[_ ]MEMORY|Segmentation fault)",
    re.I,
)
CJK_RUN_RE = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbf]+")
ASCII_TOKEN_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:/-]*")

SENSITIVE_PATH_RE = re.compile(
    r"(?:^|/)(?:\.secrets|\.ssh)(?:/|$)|"
    r"(?:^|/)(?:[^/]*\.env(?:\.[^/]+)?|id_(?:rsa|dsa|ecdsa|ed25519|[0-9]+)(?:\.pub)?|"
    r"\.netrc|\.npmrc|\.pypirc|\.?(?:credentials?|secrets?)(?:\.[^/]+)?|"
    r"[^/]*token[^/]*|opencode\.json|auth\.json|cookies\.txt|"
    r"[^/]*\.(?:pem|key|p12|pfx|keystore|jks))$",
    re.I,
)


def is_sensitive_path(path: Path) -> bool:
    """Return True if path (or its resolved symlink target) matches a secret/credential pattern."""
    raw = path.expanduser()
    candidates = [raw]
    try:
        resolved = raw.resolve()
        if resolved != raw:
            candidates.append(resolved)
    except OSError:
        pass
    return any(bool(SENSITIVE_PATH_RE.search(c.as_posix())) for c in candidates)


def tokenize_for_fts(text: str) -> str:
    """Produce a CJK-aware + identifier-friendly FTS5 token stream.

    Original raw text stays intact in the content column; this stream powers
    accurate BM25 matching for both English technical tokens and Chinese prose.
    """
    tokens: list[str] = []
    for m in ASCII_TOKEN_RE.finditer(text):
        raw = m.group(0)
        low = raw.lower()
        tokens.append(low)
        # Also split snake_case / paths / dotted identifiers for flexible recall
        parts = [p for p in re.split(r"[_.:/-]+", low) if len(p) >= 2]
        if len(parts) > 1:
            tokens.extend(parts)

    for m in CJK_RUN_RE.finditer(text):
        run = m.group(0)
        # Emit bigrams + unigrams so arbitrary Chinese substrings match cleanly
        for i in range(len(run)):
            tokens.append(run[i])
            if i + 1 < len(run):
                tokens.append(run[i : i + 2])
    return " ".join(tokens)


def build_fts_query(raw_query: str) -> str:
    """Build a safe SQLite FTS5 MATCH expression immune to punctuation syntax errors."""
    terms: list[str] = []
    for m in ASCII_TOKEN_RE.finditer(raw_query):
        tok = m.group(0).lower().strip("._:/-")
        if not tok:
            continue
        escaped = tok.replace('"', '""')
        terms.append(f'"{escaped}"')
    for m in CJK_RUN_RE.finditer(raw_query):
        run = m.group(0)
        if len(run) == 1:
            terms.append(f'"{run}"')
        else:
            bigrams = [f'"{run[i : i + 2]}"' for i in range(len(run) - 1)]
            terms.extend(bigrams)
    if not terms:
        return ""
    # Deduplicate preserving order
    seen: set[str] = set()
    uniq = [t for t in terms if not (t in seen or seen.add(t))]
    # Use OR when query has many tokens so BM25 naturally ranks multi-hit chunks highest
    joiner = " AND " if len(uniq) <= 3 else " OR "
    return joiner.join(uniq[:24])


def connect_db(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    init_schema(conn)
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS sources (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source_key TEXT NOT NULL UNIQUE,
            title TEXT NOT NULL,
            kind TEXT NOT NULL DEFAULT 'log',
            path TEXT,
            sha256 TEXT NOT NULL,
            bytes INTEGER NOT NULL,
            line_count INTEGER NOT NULL,
            chunk_count INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS chunks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source_id INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
            chunk_index INTEGER NOT NULL,
            start_line INTEGER NOT NULL,
            end_line INTEGER NOT NULL,
            heading TEXT NOT NULL DEFAULT '',
            content TEXT NOT NULL
        );

        CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
            chunk_id UNINDEXED,
            source_key UNINDEXED,
            heading_fts,
            content_fts,
            tokenize='unicode61'
        );

        CREATE TABLE IF NOT EXISTS session_notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL,
            tag TEXT NOT NULL DEFAULT 'general',
            content TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE VIRTUAL TABLE IF NOT EXISTS notes_fts USING fts5(
            note_id UNINDEXED,
            session_id UNINDEXED,
            tag_fts,
            content_fts,
            tokenize='unicode61'
        );
        """
    )
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION};")
    conn.commit()


def chunk_text(text: str, max_lines: int = 60, max_chars: int = 2800, overlap: int = 5) -> list[dict[str, Any]]:
    """Structure-aware chunker preserving exact 1-based line ranges and headings."""
    lines = text.splitlines()
    if not lines:
        return []

    chunks: list[dict[str, Any]] = []
    cur_lines: list[str] = []
    cur_chars = 0
    cur_start = 1
    cur_heading = ""

    def flush(end_line: int) -> None:
        nonlocal cur_lines, cur_chars
        if not cur_lines:
            return
        chunks.append(
            {
                "chunk_index": len(chunks),
                "start_line": cur_start,
                "end_line": end_line,
                "heading": cur_heading,
                "content": "\n".join(cur_lines),
            }
        )

    for idx, line in enumerate(lines, 1):
        is_heading = bool(HEADING_RE.match(line.strip()))
        if is_heading and cur_lines and len(cur_lines) >= 8:
            flush(idx - 1)
            cur_lines = [line]
            cur_chars = len(line) + 1
            cur_start = idx
            cur_heading = line.strip()[:120]
            continue

        if is_heading and not cur_lines:
            cur_heading = line.strip()[:120]

        cur_lines.append(line)
        cur_chars += len(line) + 1

        if len(cur_lines) >= max_lines or cur_chars >= max_chars:
            flush(idx)
            keep = min(overlap, len(cur_lines) - 1) if overlap > 0 and len(cur_lines) > 1 else 0
            if keep > 0:
                cur_lines = cur_lines[-keep:]
                cur_chars = sum(len(x) + 1 for x in cur_lines)
                cur_start = idx - keep + 1
            else:
                cur_lines = []
                cur_chars = 0
                cur_start = idx + 1

    if cur_lines:
        flush(len(lines))
    return chunks


def extract_signal_preview(text: str, limit: int = 3) -> list[str]:
    hits: list[str] = []
    for idx, line in enumerate(text.splitlines(), 1):
        if SIGNAL_LINE_RE.search(line):
            hits.append(f"L{idx}: {line.strip()[:140]}")
            if len(hits) >= limit:
                break
    return hits


def ingest_content(
    conn: sqlite3.Connection,
    content: str,
    source_key: str,
    title: str | None = None,
    kind: str = "log",
    path: str | None = None,
    max_lines: int = 60,
    max_chars: int = 2800,
    overlap: int = 5,
) -> dict[str, Any]:
    raw_bytes = content.encode("utf-8", errors="replace")
    digest = hashlib.sha256(raw_bytes).hexdigest()
    now = datetime.now(timezone.utc).isoformat()
    display_title = title or source_key

    existing = conn.execute("SELECT id, sha256, chunk_count, line_count, bytes FROM sources WHERE source_key = ?", (source_key,)).fetchone()
    if existing and existing["sha256"] == digest:
        return {
            "status": "unchanged",
            "source_key": source_key,
            "bytes": existing["bytes"],
            "lines": existing["line_count"],
            "chunks": existing["chunk_count"],
            "signals": extract_signal_preview(content),
        }

    chunks = chunk_text(content, max_lines=max_lines, max_chars=max_chars, overlap=overlap)
    line_count = len(content.splitlines())

    if existing:
        src_id = existing["id"]
        conn.execute("DELETE FROM chunks_fts WHERE source_key = ?", (source_key,))
        conn.execute("DELETE FROM chunks WHERE source_id = ?", (src_id,))
        conn.execute(
            """UPDATE sources SET title=?, kind=?, path=?, sha256=?, bytes=?, line_count=?, chunk_count=?, updated_at=?
               WHERE id=?""",
            (display_title, kind, path, digest, len(raw_bytes), line_count, len(chunks), now, src_id),
        )
    else:
        cur = conn.execute(
            """INSERT INTO sources(source_key, title, kind, path, sha256, bytes, line_count, chunk_count, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (source_key, display_title, kind, path, digest, len(raw_bytes), line_count, len(chunks), now, now),
        )
        src_id = int(cur.lastrowid)

    for ch in chunks:
        cur = conn.execute(
            """INSERT INTO chunks(source_id, chunk_index, start_line, end_line, heading, content)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (src_id, ch["chunk_index"], ch["start_line"], ch["end_line"], ch["heading"], ch["content"]),
        )
        chunk_id = int(cur.lastrowid)
        conn.execute(
            """INSERT INTO chunks_fts(chunk_id, source_key, heading_fts, content_fts)
               VALUES (?, ?, ?, ?)""",
            (chunk_id, source_key, tokenize_for_fts(ch["heading"]), tokenize_for_fts(ch["content"])),
        )
    conn.commit()
    return {
        "status": "updated" if existing else "indexed",
        "source_key": source_key,
        "bytes": len(raw_bytes),
        "lines": line_count,
        "chunks": len(chunks),
        "signals": extract_signal_preview(content),
    }


def query_chunks(
    conn: sqlite3.Connection,
    raw_query: str,
    source_key: str | None = None,
    top_k: int = 5,
    max_chars: int = 3200,
) -> dict[str, Any]:
    fts_expr = build_fts_query(raw_query)
    if not fts_expr:
        return {"query": raw_query, "fts_expr": "", "hits": [], "returned_chars": 0}

    sql = """
        SELECT c.id, s.source_key, s.kind, c.start_line, c.end_line, c.heading, c.content,
               bm25(chunks_fts, 0.0, 0.0, 2.0, 1.0) AS score
        FROM chunks_fts
        JOIN chunks c ON c.id = chunks_fts.chunk_id
        JOIN sources s ON s.id = c.source_id
        WHERE chunks_fts MATCH ?
    """
    params: list[Any] = [fts_expr]
    if source_key:
        sql += " AND s.source_key = ?"
        params.append(source_key)
    sql += " ORDER BY score ASC LIMIT ?"
    params.append(top_k)

    rows = conn.execute(sql, params).fetchall()
    hits: list[dict[str, Any]] = []
    used_chars = 0
    for r in rows:
        body = r["content"]
        remaining = max_chars - used_chars
        if remaining <= 80:
            break
        truncated = False
        if len(body) > remaining:
            body = body[: remaining - 18] + "\n... [truncated]"
            truncated = True
        used_chars += len(body)
        hits.append(
            {
                "source_key": r["source_key"],
                "kind": r["kind"],
                "lines": f"{r['start_line']}-{r['end_line']}",
                "heading": r["heading"],
                "bm25": round(float(r["score"]), 4),
                "truncated": truncated,
                "content": body,
            }
        )
    return {"query": raw_query, "fts_expr": fts_expr, "hit_count": len(hits), "returned_chars": used_chars, "hits": hits}


def add_note(conn: sqlite3.Connection, session_id: str, content: str, tag: str = "general") -> dict[str, Any]:
    now = datetime.now(timezone.utc).isoformat()
    cur = conn.execute(
        "INSERT INTO session_notes(session_id, tag, content, created_at) VALUES (?, ?, ?, ?)",
        (session_id, tag, content, now),
    )
    note_id = int(cur.lastrowid)
    conn.execute(
        "INSERT INTO notes_fts(note_id, session_id, tag_fts, content_fts) VALUES (?, ?, ?, ?)",
        (note_id, session_id, tokenize_for_fts(tag), tokenize_for_fts(content)),
    )
    conn.commit()
    return {"id": note_id, "session_id": session_id, "tag": tag, "created_at": now}


def recall_notes(conn: sqlite3.Connection, raw_query: str, session_id: str | None = None, top_k: int = 5) -> dict[str, Any]:
    fts_expr = build_fts_query(raw_query)
    if not fts_expr:
        return {"query": raw_query, "hits": []}
    sql = """
        SELECT n.id, n.session_id, n.tag, n.content, n.created_at,
               bm25(notes_fts, 0.0, 0.0, 1.5, 1.0) AS score
        FROM notes_fts
        JOIN session_notes n ON n.id = notes_fts.note_id
        WHERE notes_fts MATCH ?
    """
    params: list[Any] = [fts_expr]
    if session_id:
        sql += " AND n.session_id = ?"
        params.append(session_id)
    sql += " ORDER BY score ASC LIMIT ?"
    params.append(top_k)
    rows = conn.execute(sql, params).fetchall()
    return {
        "query": raw_query,
        "hits": [
            {
                "id": r["id"],
                "session_id": r["session_id"],
                "tag": r["tag"],
                "created_at": r["created_at"],
                "bm25": round(float(r["score"]), 4),
                "content": r["content"],
            }
            for r in rows
        ],
    }


def list_sources(conn: sqlite3.Connection) -> dict[str, Any]:
    rows = conn.execute(
        "SELECT source_key, kind, bytes, line_count, chunk_count, updated_at FROM sources ORDER BY updated_at DESC"
    ).fetchall()
    note_count = int(conn.execute("SELECT COUNT(*) FROM session_notes").fetchone()[0])
    total_bytes = sum(int(r["bytes"]) for r in rows)
    return {
        "source_count": len(rows),
        "total_bytes": total_bytes,
        "note_count": note_count,
        "sources": [dict(r) for r in rows],
    }


def prune_sources(conn: sqlite3.Connection, key: str | None = None, keep_days: int | None = None) -> dict[str, Any]:
    removed: list[str] = []
    if key:
        row = conn.execute("SELECT id, source_key FROM sources WHERE source_key = ?", (key,)).fetchone()
        if row:
            conn.execute("DELETE FROM chunks_fts WHERE source_key = ?", (key,))
            conn.execute("DELETE FROM sources WHERE id = ?", (row["id"],))
            removed.append(key)
    elif keep_days is not None:
        cutoff = (datetime.now(timezone.utc) - timedelta(days=keep_days)).isoformat()
        rows = conn.execute("SELECT id, source_key FROM sources WHERE updated_at < ?", (cutoff,)).fetchall()
        for r in rows:
            conn.execute("DELETE FROM chunks_fts WHERE source_key = ?", (r["source_key"],))
            conn.execute("DELETE FROM sources WHERE id = ?", (r["id"],))
            removed.append(r["source_key"])
    conn.commit()
    return {"removed_count": len(removed), "removed": removed}


def run_benchmark(size_mb: float = 2.0, queries: int = 20) -> dict[str, Any]:
    """Measure local ingestion throughput, context reduction, and BM25 latency."""
    block = (
        "# Epoch Training Telemetry\n"
        "[INFO] step=1024 loss=0.3182 lr=3e-5 throughput=412.5 tok/s\n"
        "[INFO] eval_split=val_clean top1=88.42% memory_allocated=11.4GB\n"
        "[WARN] dataloader worker retry=1 latency_ms=14.2\n"
        "# 中文实验日志片段\n"
        "验证批次完成，双栏排版与注意力掩码对齐正常，无显存溢出告警。\n"
    )
    target_bytes = max(65536, int(size_mb * 1024 * 1024))
    repeats = max(1, target_bytes // len(block.encode("utf-8")))
    needle_en = "[ERROR] CUDA_OUT_OF_MEMORY at encoder_block_11 batch_size=64 during validation\n"
    needle_zh = "关键排障结论：关闭验证阶段梯度追踪后显存峰值从 22.8 GB 降至 7.1 GB，指标保持 91.4%。\n"
    parts = [block] * repeats
    parts.insert(len(parts) // 3, needle_en)
    parts.insert((2 * len(parts)) // 3, needle_zh)
    corpus = "".join(parts)
    raw_bytes = len(corpus.encode("utf-8"))

    probe_queries = [
        "CUDA_OUT_OF_MEMORY encoder_block_11",
        "梯度追踪 显存峰值 91.4",
        "dataloader worker retry latency_ms",
        "注意力掩码 双栏排版",
    ]

    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "bench.db"
        conn = connect_db(db)
        try:
            t0 = time.perf_counter()
            ing = ingest_content(conn, corpus, source_key="bench-log", kind="log")
            ingest_ms = (time.perf_counter() - t0) * 1000.0

            latencies_ms: list[float] = []
            returned_sizes: list[int] = []
            for i in range(max(1, queries)):
                q = probe_queries[i % len(probe_queries)]
                tq = time.perf_counter()
                res = query_chunks(conn, q, source_key="bench-log", top_k=3, max_chars=2400)
                latencies_ms.append((time.perf_counter() - tq) * 1000.0)
                returned_sizes.append(res["returned_chars"])

            latencies_ms.sort()
            p50 = latencies_ms[len(latencies_ms) // 2]
            p95 = latencies_ms[min(len(latencies_ms) - 1, int(len(latencies_ms) * 0.95))]
            avg_ret = sum(returned_sizes) / len(returned_sizes)
            reduction_pct = (1.0 - (avg_ret / max(raw_bytes, 1))) * 100.0
            db_bytes = db.stat().st_size if db.is_file() else 0
            return {
                "raw_mb": round(raw_bytes / (1024 * 1024), 2),
                "lines": ing["lines"],
                "chunks": ing["chunks"],
                "ingest_ms": round(ingest_ms, 1),
                "ingest_mb_per_s": round((raw_bytes / (1024 * 1024)) / max(ingest_ms / 1000.0, 1e-6), 2),
                "query_p50_ms": round(p50, 2),
                "query_p95_ms": round(p95, 2),
                "avg_returned_bytes": int(round(avg_ret)),
                "context_reduction_pct": round(reduction_pct, 3),
                "db_mb": round(db_bytes / (1024 * 1024), 2),
            }
        finally:
            conn.close()


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="ctx-index", description="Zero-Dependency SQLite FTS5 Context Slimmer for AI Agents")
    p.add_argument("--db", type=Path, default=DEFAULT_DB, help="Path to SQLite index DB")
    sub = p.add_subparsers(dest="cmd", required=True)

    p_in = sub.add_parser("ingest", help="Chunk and index a file or stdin ('-')")
    p_in.add_argument("input", help="File path or '-' for stdin")
    p_in.add_argument("--key", type=str, default=None, help="Stable source key (default: filename)")
    p_in.add_argument("--title", type=str, default=None)
    p_in.add_argument("--kind", choices=["log", "doc", "web", "code", "other"], default="log")
    p_in.add_argument("--max-lines", type=int, default=60)
    p_in.add_argument("--max-chars", type=int, default=2800)
    p_in.add_argument("--overlap", type=int, default=5)
    p_in.add_argument("--json", action="store_true")

    p_q = sub.add_parser("query", help="BM25 search across indexed sources")
    p_q.add_argument("query", type=str)
    p_q.add_argument("--source", type=str, default=None)
    p_q.add_argument("--top-k", type=int, default=5)
    p_q.add_argument("--max-chars", type=int, default=3200)
    p_q.add_argument("--json", action="store_true")

    p_note = sub.add_parser("note", help="Record a compact session note to survive /compact")
    p_note.add_argument("text", type=str)
    p_note.add_argument("--session", type=str, default="default")
    p_note.add_argument("--tag", type=str, default="general")

    p_rec = sub.add_parser("recall", help="BM25 search across saved session notes")
    p_rec.add_argument("query", type=str)
    p_rec.add_argument("--session", type=str, default=None)
    p_rec.add_argument("--top-k", type=int, default=5)
    p_rec.add_argument("--json", action="store_true")

    p_ls = sub.add_parser("list", help="List indexed sources and DB stats")
    p_ls.add_argument("--json", action="store_true")

    p_pr = sub.add_parser("prune", help="Delete indexed sources by key or age")
    p_pr.add_argument("--key", type=str, default=None)
    p_pr.add_argument("--keep-days", type=int, default=None)

    p_bn = sub.add_parser("bench", help="Benchmark local FTS5 ingestion throughput & BM25 query latency")
    p_bn.add_argument("--size-mb", type=float, default=2.0, help="Synthetic mixed EN/CJK log size in MB")
    p_bn.add_argument("--queries", type=int, default=20, help="Number of BM25 probe queries")
    p_bn.add_argument("--json", action="store_true")

    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    conn = connect_db(args.db)
    try:
        if args.cmd == "ingest":
            if args.input == "-":
                text = sys.stdin.read()
                key = args.key or f"stdin-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}"
                src_path = None
            else:
                raw_p = Path(args.input).expanduser()
                if is_sensitive_path(raw_p):
                    msg = f"Refused to index potential credential/secret file: {raw_p.name}"
                    if args.json:
                        print(json.dumps({"status": "skipped", "error": msg, "path": str(raw_p)}, ensure_ascii=False))
                    else:
                        print(f"WARNING: {msg}", file=sys.stderr)
                    return 2
                p = raw_p.resolve()
                if not p.is_file():
                    print(f"ERROR: file not found: {p}", file=sys.stderr)
                    return 2
                text = p.read_text(encoding="utf-8", errors="replace")
                key = args.key or p.name
                src_path = str(p)

            res = ingest_content(
                conn,
                content=text,
                source_key=key,
                title=args.title,
                kind=args.kind,
                path=src_path,
                max_lines=args.max_lines,
                max_chars=args.max_chars,
                overlap=args.overlap,
            )
            if args.json:
                print(json.dumps(res, indent=2, ensure_ascii=False))
            else:
                kb = res["bytes"] / 1024.0
                print(f"[{res['status'].upper()}] key={res['source_key']} | {kb:.1f} KB, {res['lines']} lines -> {res['chunks']} chunks")
                if res["signals"]:
                    print("  High-signal lines:")
                    for s in res["signals"]:
                        print(f"    {s}")
                print(f"  Next: ctx-index query '<keywords>' --source {res['source_key']}")
            return 0

        if args.cmd == "query":
            res = query_chunks(conn, args.query, source_key=args.source, top_k=args.top_k, max_chars=args.max_chars)
            if args.json:
                print(json.dumps(res, indent=2, ensure_ascii=False))
            else:
                print(f"QUERY '{res['query']}' -> {res['hit_count']} hit(s) ({res['returned_chars']} chars)")
                for i, h in enumerate(res["hits"], 1):
                    hdr = f" | {h['heading']}" if h["heading"] else ""
                    print(f"\n[{i}] {h['source_key']} L{h['lines']}{hdr} (bm25={h['bm25']})")
                    print(h["content"])
            return 0

        if args.cmd == "note":
            res = add_note(conn, session_id=args.session, content=args.text, tag=args.tag)
            print(f"[NOTE #{res['id']}] session={res['session_id']} tag={res['tag']}")
            return 0

        if args.cmd == "recall":
            res = recall_notes(conn, args.query, session_id=args.session, top_k=args.top_k)
            if args.json:
                print(json.dumps(res, indent=2, ensure_ascii=False))
            else:
                print(f"RECALL '{res['query']}' -> {len(res['hits'])} note(s)")
                for h in res["hits"]:
                    print(f"  - [#{h['id']} {h['session_id']}/{h['tag']}] {h['content']}")
            return 0

        if args.cmd == "list":
            res = list_sources(conn)
            if args.json:
                print(json.dumps(res, indent=2, ensure_ascii=False))
            else:
                print(f"DB {args.db} | {res['source_count']} sources ({res['total_bytes']/1024:.1f} KB) | {res['note_count']} notes")
                for s in res["sources"]:
                    print(f"  - {s['source_key']} ({s['kind']}, {s['bytes']/1024:.1f} KB, {s['chunk_count']} chunks, updated {s['updated_at'][:19]})")
            return 0

        if args.cmd == "prune":
            if not args.key and args.keep_days is None:
                print("ERROR: supply --key <name> or --keep-days <N>", file=sys.stderr)
                return 2
            res = prune_sources(conn, key=args.key, keep_days=args.keep_days)
            print(f"PRUNED {res['removed_count']} source(s): {', '.join(res['removed']) or 'none'}")
            return 0

        if args.cmd == "bench":
            res = run_benchmark(size_mb=args.size_mb, queries=args.queries)
            if args.json:
                print(json.dumps(res, indent=2, ensure_ascii=False))
            else:
                print(
                    f"[BENCH] {res['raw_mb']} MB ({res['lines']} lines -> {res['chunks']} chunks) | "
                    f"ingest={res['ingest_ms']} ms ({res['ingest_mb_per_s']} MB/s) | "
                    f"BM25 p50={res['query_p50_ms']} ms, p95={res['query_p95_ms']} ms | "
                    f"context reduction={res['context_reduction_pct']}% "
                    f"(avg {res['avg_returned_bytes']} B returned) | db={res['db_mb']} MB"
                )
            return 0
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
