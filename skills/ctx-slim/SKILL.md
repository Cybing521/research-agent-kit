---
name: ctx-slim
description: "Keep large build logs, test traces, and scraped documents outside the LLM context window using zero-dependency local SQLite FTS5 + BM25 search (`ctx-index`), plus compact session notes that survive `/compact`."
---

# Context Slimming with `ctx-index`

Use `ctx-index` whenever a command output, experiment log, or fetched document exceeds ~10 KB so raw boilerplate does not flood your context window.

## Rules

1. **Pipe verbose runs instead of dumping raw stdout**:
   ```bash
   pytest -vv 2>&1 | ctx-index ingest - --key pytest-latest --kind log
   ```
2. **Query only the exact lines needed** (supports English technical tokens and Chinese substrings):
   ```bash
   ctx-index query "AssertionError timeout" --source pytest-latest --top-k 5 --max-chars 2800
   ```
3. **Persist key facts before `/compact` or switching chats**:
   ```bash
   ctx-index note --session exp-01 --tag metric "ViT-B baseline achieved 84.2% on split A"
   ctx-index recall "ViT baseline" --session exp-01
   ```
4. **MCP Server option**: Register `ctx-index-mcp` as a zero-dependency stdio MCP server (`ctx_ingest_file`, `ctx_ingest_text`, `ctx_query`, `ctx_note`, `ctx_recall`, `ctx_list`) when native tool calls are preferred over shell piping.
5. **Stay read-only and credential-safe**: `ctx-index` and `ctx-index-mcp` execute zero shell commands, refuse common secret/credential filenames (`.env`, `*.pem`, `id_rsa`, etc.), and pass through zero environment credentials; prune old caches with `ctx-index prune --keep-days 14`.
