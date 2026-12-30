#!/usr/bin/env python3
"""ctx-index-mcp — Zero-Dependency Stdio MCP Server for ctx-index.

Implements JSON-RPC 2.0 Model Context Protocol (MCP) over stdio using only
Python 3.10+ standard library. Supports both newline-delimited JSON-RPC
(modern MCP stdio) and Content-Length framed messages.

Security boundary:
- ZERO shell execution (no bash/python eval sandbox)
- ZERO credential passthrough or outbound network calls
- Built-in secret-filename guard on ctx_ingest_file
"""
from __future__ import annotations

import argparse
import importlib.machinery
import importlib.util
import json
import re
import sys
from pathlib import Path
from typing import Any

try:
    from research_agent_kit import __version__, ctx_index
except ImportError:  # Support running as standalone script (e.g., ~/.agents/bin/ctx-index-mcp)
    _here = Path(__file__).resolve().parent
    _cand = next((p for p in (_here / "ctx_index.py", _here / "ctx-index") if p.is_file()), None)
    if _cand is None:
        raise ImportError(f"Could not locate sibling ctx_index.py or ctx-index next to {__file__}")
    _loader = importlib.machinery.SourceFileLoader("ctx_index", str(_cand))
    _spec = importlib.util.spec_from_loader("ctx_index", _loader)
    assert _spec is not None
    ctx_index = importlib.util.module_from_spec(_spec)
    _loader.exec_module(ctx_index)
    __version__ = "0.2.0"

SUPPORTED_PROTOCOL_VERSIONS = {"2024-11-05", "2025-03-26", "2025-06-18"}

SENSITIVE_PATH_RE = re.compile(
    r"(?:^|/)(?:\.env(?:\.[^/]+)?|id_(?:rsa|dsa|ecdsa|ed25519)(?:\.pub)?|\.netrc|\.npmrc|\.pypirc|"
    r"credentials(?:\.[^/]+)?|secrets?(?:\.[^/]+)?|auth\.json|cookies\.txt|[^/]*\.(?:pem|key|p12|pfx|keystore))$",
    re.I,
)

TOOLS: list[dict[str, Any]] = [
    {
        "name": "ctx_ingest_file",
        "description": (
            "Chunk and index a local log, markdown, code, or text file into the local SQLite FTS5 store, "
            "returning only a compact summary and high-signal error lines instead of dumping raw file contents."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Path to the local text/log file to index."},
                "key": {"type": "string", "description": "Optional stable source key (defaults to filename)."},
                "kind": {"type": "string", "enum": ["log", "doc", "web", "code", "other"], "default": "log"},
                "max_lines": {"type": "integer", "default": 60, "minimum": 10, "maximum": 300},
            },
            "required": ["path"],
        },
    },
    {
        "name": "ctx_ingest_text",
        "description": (
            "Chunk and index verbose inline text (e.g., command logs or fetched pages) into SQLite FTS5 "
            "and return only a compact summary."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Raw text content to index."},
                "key": {"type": "string", "description": "Stable source key for later queries."},
                "title": {"type": "string", "description": "Optional human-readable title."},
                "kind": {"type": "string", "enum": ["log", "doc", "web", "code", "other"], "default": "log"},
            },
            "required": ["text", "key"],
        },
    },
    {
        "name": "ctx_query",
        "description": (
            "Run BM25 full-text search (CJK + English aware) across indexed sources and return only the "
            "top matching line-numbered snippets under a strict character budget."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search keywords (English identifiers or Chinese text)."},
                "source": {"type": "string", "description": "Optional source_key filter."},
                "top_k": {"type": "integer", "default": 5, "minimum": 1, "maximum": 20},
                "max_chars": {"type": "integer", "default": 3200, "minimum": 200, "maximum": 12000},
            },
            "required": ["query"],
        },
    },
    {
        "name": "ctx_note",
        "description": "Save a concise verified fact, metric, or decision into the local SQLite store so it survives /compact.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Concise fact or metric to persist."},
                "session": {"type": "string", "default": "default", "description": "Session or project tag."},
                "tag": {"type": "string", "default": "general", "description": "Category tag (metric, decision, bug, layout)."},
            },
            "required": ["text"],
        },
    },
    {
        "name": "ctx_recall",
        "description": "Search saved session notes with BM25 ranking after context compaction or in a fresh session.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Keywords to recall."},
                "session": {"type": "string", "description": "Optional session filter."},
                "top_k": {"type": "integer", "default": 5, "minimum": 1, "maximum": 20},
            },
            "required": ["query"],
        },
    },
    {
        "name": "ctx_list",
        "description": "List indexed sources, byte totals, and saved note count in the local context index.",
        "inputSchema": {"type": "object", "properties": {}},
    },
]


def is_sensitive_path(path: Path) -> bool:
    norm = path.as_posix()
    return bool(SENSITIVE_PATH_RE.search(norm))


def handle_tool_call(db_path: Path, name: str, args: dict[str, Any]) -> dict[str, Any]:
    conn = ctx_index.connect_db(db_path)
    try:
        if name == "ctx_ingest_file":
            raw_path = str(args.get("path") or "").strip()
            if not raw_path:
                return _tool_error("Missing required argument 'path'.")
            p = Path(raw_path).expanduser().resolve()
            if is_sensitive_path(p):
                return _tool_error(f"Refused to index potential credential/secret file: {p.name}")
            if not p.is_file():
                return _tool_error(f"File not found: {p}")
            text = p.read_text(encoding="utf-8", errors="replace")
            res = ctx_index.ingest_content(
                conn,
                content=text,
                source_key=str(args.get("key") or p.name),
                kind=str(args.get("kind") or "log"),
                path=str(p),
                max_lines=int(args.get("max_lines") or 60),
            )
            return _tool_ok(res)

        if name == "ctx_ingest_text":
            text = str(args.get("text") or "")
            key = str(args.get("key") or "").strip()
            if not key:
                return _tool_error("Missing required argument 'key'.")
            res = ctx_index.ingest_content(
                conn,
                content=text,
                source_key=key,
                title=args.get("title"),
                kind=str(args.get("kind") or "log"),
            )
            return _tool_ok(res)

        if name == "ctx_query":
            q = str(args.get("query") or "").strip()
            if not q:
                return _tool_error("Missing required argument 'query'.")
            res = ctx_index.query_chunks(
                conn,
                raw_query=q,
                source_key=args.get("source"),
                top_k=int(args.get("top_k") or 5),
                max_chars=int(args.get("max_chars") or 3200),
            )
            return _tool_ok(res)

        if name == "ctx_note":
            text = str(args.get("text") or "").strip()
            if not text:
                return _tool_error("Missing required argument 'text'.")
            res = ctx_index.add_note(
                conn,
                session_id=str(args.get("session") or "default"),
                content=text,
                tag=str(args.get("tag") or "general"),
            )
            return _tool_ok(res)

        if name == "ctx_recall":
            q = str(args.get("query") or "").strip()
            if not q:
                return _tool_error("Missing required argument 'query'.")
            res = ctx_index.recall_notes(
                conn,
                raw_query=q,
                session_id=args.get("session"),
                top_k=int(args.get("top_k") or 5),
            )
            return _tool_ok(res)

        if name == "ctx_list":
            return _tool_ok(ctx_index.list_sources(conn))

        return _tool_error(f"Unknown tool: {name}")
    except Exception as exc:
        return _tool_error(str(exc))
    finally:
        conn.close()


def _tool_ok(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "content": [{"type": "text", "text": json.dumps(payload, indent=2, ensure_ascii=False)}],
        "isError": False,
    }


def _tool_error(message: str) -> dict[str, Any]:
    return {
        "content": [{"type": "text", "text": json.dumps({"error": message}, ensure_ascii=False)}],
        "isError": True,
    }


def handle_rpc_request(db_path: Path, req: dict[str, Any]) -> dict[str, Any] | None:
    method = req.get("method")
    req_id = req.get("id")
    params = req.get("params") or {}

    # JSON-RPC notifications have no id and expect no response
    if req_id is None:
        return None

    if method == "initialize":
        client_ver = str(params.get("protocolVersion") or "2024-11-05")
        proto = client_ver if client_ver in SUPPORTED_PROTOCOL_VERSIONS else "2024-11-05"
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": proto,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "research-agent-kit-ctx-index", "version": __version__},
            },
        }

    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}

    if method == "tools/call":
        name = str(params.get("name") or "")
        arguments = params.get("arguments") or {}
        if not isinstance(arguments, dict):
            arguments = {}
        return {"jsonrpc": "2.0", "id": req_id, "result": handle_tool_call(db_path, name, arguments)}

    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def read_message(stream: Any) -> tuple[dict[str, Any] | None, str]:
    """Read either a Content-Length framed or newline-delimited JSON-RPC message."""
    while True:
        line = stream.readline()
        if not line:
            return None, "jsonl"
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.lower().startswith(b"content-length:"):
            length = int(stripped.split(b":", 1)[1].strip())
            # Consume remaining headers until empty line
            while True:
                hdr = stream.readline()
                if not hdr or hdr in (b"\r\n", b"\n"):
                    break
            body = stream.read(length)
            return json.loads(body.decode("utf-8")), "framed"
        return json.loads(stripped.decode("utf-8")), "jsonl"


def write_message(stream: Any, payload: dict[str, Any], framing: str) -> None:
    encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    if framing == "framed":
        header = f"Content-Length: {len(encoded)}\r\n\r\n".encode("ascii")
        stream.write(header + encoded)
    else:
        stream.write(encoded + b"\n")
    stream.flush()


def serve_stdio(db_path: Path, in_stream: Any = None, out_stream: Any = None) -> int:
    stdin = in_stream if in_stream is not None else sys.stdin.buffer
    stdout = out_stream if out_stream is not None else sys.stdout.buffer

    while True:
        try:
            msg, framing = read_message(stdin)
        except json.JSONDecodeError as exc:
            write_message(
                stdout,
                {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": f"Parse error: {exc}"}},
                "jsonl",
            )
            continue
        if msg is None:
            break
        resp = handle_rpc_request(db_path, msg)
        if resp is not None:
            write_message(stdout, resp, framing)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="ctx-index-mcp",
        description="Zero-dependency stdio MCP Server for ctx-index (read-only FTS5 indexing & recall).",
    )
    p.add_argument("--db", type=Path, default=ctx_index.DEFAULT_DB, help="Path to SQLite index DB")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return serve_stdio(args.db)


if __name__ == "__main__":
    raise SystemExit(main())
