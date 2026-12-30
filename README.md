# research-agent-kit

**Zero-dependency Python CLIs, Stdio MCP Server & portable Agent Skills for AI-assisted engineering and academic research.**

[English](README.md) | [中文说明](README_zh.md)

[![CI](https://github.com/Cybing521/research-agent-kit/actions/workflows/ci.yml/badge.svg)](https://github.com/Cybing521/research-agent-kit/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/Cybing521/research-agent-kit?display_name=tag)](https://github.com/Cybing521/research-agent-kit/releases)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![Zero Dependencies](https://img.shields.io/badge/dependencies-zero%20(stdlib%20only)-brightgreen.svg)](#installation)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

<p align="center">
  <img src="assets/overview.svg" alt="research-agent-kit architecture overview" width="100%"/>
</p>

## Why This Exists

When running autonomous coding and research agents (**Codex, Claude Code, Gemini CLI, Antigravity, OpenCode, Cursor**), three failure modes happen repeatedly:

1. **Context Window Bloat & Unsafe Sandboxes**: Build logs, test traces, and scraped docs dump 50 KB–10 MB straight into the context window, triggering premature `/compact` amnesia. Yet third-party MCP plugins that execute shell commands with credential passthrough can silently bypass local security hooks.
2. **Blind LaTeX Page-Budget Squeezing**: Agents forcing a paper under a 6- or 8-page conference cap often fix page 3 while breaking page 5, push ink into forbidden official margins (which LaTeX `.log` never reports), or silently drop numbers, equations, and citations.
3. **Expensive Figure Rework**: Jumping directly from raw prose to SVG/PPTX/image prompts produces box-stack flowcharts, illegible `< 5 pt` printed text after scaling, and ambiguous boundary-case branches.

`research-agent-kit` packages **four stdlib-only Python entry points + three portable `SKILL.md` templates** to solve all three deterministically with **zero runtime dependencies, zero shell execution, and zero telemetry**.

## Core Tools

| Tool | Problem Solved | Key Capabilities |
|---|---|---|
| **`ctx-index`** | Context bloat & post-`/compact` amnesia | Local SQLite FTS5 + BM25 search; **English + CJK bigram** tokenization; stdin pipe ingestion; `/compact`-proof `note`/`recall`; built-in `bench` |
| **`ctx-index-mcp`** | Drop-in MCP integration without Node/sandbox risk | Stdlib-only JSON-RPC 2.0 **stdio MCP server** (`ctx_ingest_file`, `ctx_ingest_text`, `ctx_query`, `ctx_note`, `ctx_recall`, `ctx_list`); built-in secret-filename guard |
| **`tex-vto`** | Blind LaTeX edits, margin breaches & `.bbl` drift | 6-axis **scientific content-integrity lock** (strips layout dimensions); `.log` audit; **stdlib PGM pixel `margin-check`** (IEEE/NeurIPS/CVPR/ICLR/ACM presets, no Pillow required); `bbl-diff`; `snapshot`/`rollback`; `render` |
| **`fig-spec`** | Box-stack diagrams & tiny printed labels | Phase 0 blueprint (`Context Enricher`, `Caption Sharpener`, `Structural Retriever`); **Planner vs. Stylist** separation; printed `>= 7.0 pt` legibility math, de-boxing audit & brief compiler |

## Installation & Zero-Clone Tryout

Requires only **Python 3.10+** (standard library `sqlite3` with FTS5). Zero mandatory third-party packages.

```bash
# Option A: Try immediately without cloning (requires uv)
uvx --from git+https://github.com/Cybing521/research-agent-kit ctx-index --help

# Option B: Local editable install
git clone https://github.com/Cybing521/research-agent-kit.git
cd research-agent-kit
pip install -e .
```

Optional extras:
- `poppler` (`brew install poppler` or `apt install poppler-utils`) for `tex-vto margin-check`, `tex-vto render`, and PDF page/font inspection.
- `pip install -e ".[sheet]"` (Pillow) only if you want stitched multi-page contact sheets via `tex-vto render --sheet` (`margin-check` itself needs **no Pillow**).

## Plug-and-Play MCP Setup (`ctx-index-mcp`)

Add this to your MCP client config (**Claude Code, Codex, Cursor, Antigravity, OpenCode**) to get local FTS5 context slimming and cross-`/compact` memory with **zero Node runtime and zero arbitrary shell execution**:

```json
{
  "mcpServers": {
    "ctx-index": {
      "command": "ctx-index-mcp",
      "args": []
    }
  }
}
```

Or run directly without installing via `uvx` or `python3 -m research_agent_kit.mcp_server`.

## 30-Second Quickstart

### 1. Slim Verbose Logs & Recall Across `/compact` (`ctx-index`)

```bash
# Ingest a file or pipe stdout directly (only a compact summary hits the LLM)
ctx-index ingest examples/sample_build.log --key build-1 --kind log
# Or pipe live commands:
# pytest -vv 2>&1 | ctx-index ingest - --key pytest-run

# BM25 search (handles English identifiers, punctuation, and Chinese text seamlessly)
ctx-index query "CUDA_OUT_OF_MEMORY encoder_block_7" --source build-1
ctx-index query "显存 梯度跟踪" --source build-1

# Persist key facts before /compact and recall later
ctx-index note --session paper-a --tag metric "Baseline ViT-B reached 86.6% on Split-A"
ctx-index recall "ViT baseline" --session paper-a

# Reproduce local latency & context-reduction numbers on your own machine
ctx-index bench --size-mb 2.0 --queries 20
```

### Measured Local Benchmark (`ctx-index bench`, Apple Silicon, Python Stdlib SQLite FTS5)

| Synthetic Mixed EN/CJK Log | Lines -> Chunks | Ingest Time | BM25 Query p50 / p95 | Avg Returned Payload | Context Reduction |
|---|---:|---:|---:|---:|---:|
| **2.0 MB** | 39,566 -> 4,946 | 352.0 ms (5.68 MB/s) | **5.55 ms** / 7.14 ms | 794 B | **99.962%** |
| **10.0 MB** | 197,846 -> 24,731 | 1,866.4 ms (5.36 MB/s) | **27.17 ms** / 29.00 ms | 794 B | **99.992%** |

> **Future Rust-ready schema**: `ctx-index` uses a plain versioned SQLite3 + FTS5 schema (`PRAGMA user_version = 1`, WAL mode, zero Python-specific serialization). For single-session or multi-megabyte logs, stdlib Python + C SQLite FTS5 already responds in single-digit milliseconds; if your cross-workspace archive grows to gigabytes, a Rust (`rusqlite`) drop-in can open the exact same `.db` file with zero migration.

### 2. Guard LaTeX Page-Budget & Margin Compliance (`tex-vto`)

```bash
# Step 1: Lock scientific content & save a rollback point BEFORE touching layout
tex-vto lock examples/sample_paper.tex --out .vto_lock.json
tex-vto snapshot examples/ --tag before-pass-1

# Step 2: After layout tweaks and recompiling:
tex-vto check-integrity examples/sample_paper.tex --lock .vto_lock.json
tex-vto audit examples/sample_paper.tex --max-pages 6

# Step 3: Pixel-scan rendered pages for invisible margin ink infringement (no Pillow needed)
tex-vto margin-check main.pdf --preset ieee-icme
# For anonymous double-blind PDFs with outer review line numbers:
tex-vto margin-check main.pdf --preset ieee-icme --review-mode
# Presets: ieee-icme | ieee-trans | neurips | cvpr | iclr | acmart (or --top/--bottom/--left/--right)

# Step 4: Verify bilingual/paired .bbl citation order stayed byte-exact
tex-vto bbl-diff main.bbl main_cn.bbl

# Step 5: Render ALL physical pages (+ optional sheet) and rollback any cascading regression
tex-vto render main.pdf --out-dir .vto_pages --dpi 150 --sheet
tex-vto rollback examples/ --tag before-pass-1
```

### 3. Pre-Validate Scientific Figure Blueprints (`fig-spec`)

```bash
fig-spec init --out my_fig1.json --id fig1 --role architecture --width-mm 170
fig-spec validate examples/sample_fig_spec.json
fig-spec prompt examples/sample_fig_spec.json --out fig1_brief.md
```

## Portable Agent Skills

Ready-to-use `SKILL.md` templates live under [`skills/`](skills/) and work across **Claude Code, Codex, Gemini CLI, Antigravity, OpenCode, and Cursor**:

- [`skills/ctx-slim/SKILL.md`](skills/ctx-slim/SKILL.md) — Pipe large logs into `ctx-index` / `ctx-index-mcp` and persist `/compact` notes.
- [`skills/latex-vto-loop/SKILL.md`](skills/latex-vto-loop/SKILL.md) — Enforce the 5-category VTO visual loop, integrity lock, pixel margin probe, `.bbl` check, and rollback discipline.
- [`skills/figure-blueprint/SKILL.md`](skills/figure-blueprint/SKILL.md) — Require a validated Phase 0 blueprint before drawing diagrams.

## Security & Design Principles

- **Zero Shell Execution**: `ctx-index` and `ctx-index-mcp` never spawn shells or run user code; your existing `PreToolUse` / security guardrails cannot be bypassed.
- **Secret-Filename Guard**: `ctx_ingest_file` refuses common credential/secret paths (`.env`, `id_rsa`, `*.pem`, `*.key`, `credentials*`, `.netrc`, etc.).
- **Zero Telemetry & Offline-First**: Zero outbound network requests, zero API keys required.

## License

MIT License — see [LICENSE](LICENSE).
