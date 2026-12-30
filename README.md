# research-agent-kit

**Zero-dependency Python CLI toolkit & portable Agent Skills for AI-assisted engineering and academic research.**

[English](README.md) | [中文说明](README_zh.md)

[![CI](https://github.com/Cybing521/research-agent-kit/actions/workflows/ci.yml/badge.svg)](https://github.com/Cybing521/research-agent-kit/actions/workflows/ci.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![Zero Dependencies](https://img.shields.io/badge/dependencies-zero%20(stdlib%20only)-brightgreen.svg)](#installation)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

---

## Why This Exists

When running autonomous coding and research agents (**Codex, Claude Code, Gemini CLI, Antigravity, OpenCode, Cursor**), three failure modes happen repeatedly:

1. **Context Window Bloat**: Verbose build logs, test traces, and scraped docs dump 50–500 KB straight into the context window, burning tokens and triggering premature compaction. Yet third-party MCP sandboxes that execute shell code with credential passthrough can bypass local security hooks.
2. **Blind LaTeX Page-Budget Edits**: Agents trying to squeeze a conference paper under a strict 6- or 8-page limit often fix page 3 while breaking page 5—or worse, silently dropping numbers, equations, or citations.
3. **Expensive Figure Rework**: Jumping straight from raw prose to SVG/PPTX/image prompts yields box-stack flowcharts, illegible `< 5 pt` printed text after scaling, and missing boundary-case branches.

`research-agent-kit` distills the core architectural ideas behind local FTS5 context indexing, vision-in-the-loop typesetting optimization (VTO), and structured pre-plot figure planning into **three tiny, auditable, stdlib-only Python CLIs + portable `SKILL.md` templates**.

---

## Three Core Tools

| CLI | Problem Solved | Key Capabilities |
|---|---|---|
| **`ctx-index`** | Context bloat & post-`/compact` amnesia | Local SQLite FTS5 + BM25 search over chunked logs/docs; **CJK + English** tokenization; stdin pipe ingestion; `/compact`-proof session `note`/`recall`; **zero shell exec, zero credential passthrough** |
| **`tex-vto`** | Blind LaTeX layout tweaks & silent tampering | 6-axis **scientific content-integrity lock** (citations, labels/refs, numbers with layout dimensions stripped, math blocks, headings, `.bbl` hash); `.log` & PDF audit; `snapshot`/`rollback`; full-page `pdftoppm` rendering + optional contact sheet |
| **`fig-spec`** | Box-stack diagrams & unreadable printed labels | Phase 0 structured blueprint (`Context Enricher`, `Caption Sharpener`, `Structural Retriever`); **Planner vs. Stylist** separation; deterministic printed `>= 7.0 pt` legibility math, de-boxing audit, raw-token leak check, and handoff brief compiler |

```text
  Verbose logs / docs ──▶ ctx-index (SQLite FTS5 + BM25) ──▶ Top-K snippets (no context bloat)
  LaTeX manuscript    ──▶ tex-vto (lock -> audit -> render -> Keep/Rollback) ──▶ Safe page budget
  Raw method prose    ──▶ fig-spec (Phase 0 blueprint -> 8-rule gate -> brief) ──▶ Clean Fig 1
```

---

## Installation

Requires only **Python 3.10+** (standard library `sqlite3` with FTS5). Zero mandatory third-party packages.

```bash
git clone https://github.com/Cybing521/research-agent-kit.git
cd research-agent-kit
pip install --no-build-isolation --no-deps -e .
```

Optional extras:
- `poppler` (`brew install poppler` or `apt install poppler-utils`) for `tex-vto render` and PDF page/font inspection.
- `pip install Pillow` (or `pip install -e ".[sheet]"`) for stitched multi-page contact sheets in `tex-vto render --sheet`.

You can also run any module directly as a standalone single-file script without installing the package (`python3 src/research_agent_kit/ctx_index.py --help`).

---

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
```

> **Future Rust-ready schema**: `ctx-index` uses a plain, versioned SQLite3 + FTS5 schema (`PRAGMA user_version = 1`, WAL mode, zero Python-specific serialization). When your local index grows from megabytes to gigabytes across all workspaces, you can drop in a Rust (`rusqlite`) binary with the exact same CLI and database file—zero migration needed.

### 2. Guard LaTeX Page-Budget Tuning (`tex-vto`)

```bash
# Step 1: Lock scientific content & save a rollback point BEFORE touching layout
tex-vto lock examples/sample_paper.tex --out .vto_lock.json
tex-vto snapshot examples/ --tag before-pass-1

# Step 2: After layout tweaks (spacing/floats/widths) and recompiling:
tex-vto check-integrity examples/sample_paper.tex --lock .vto_lock.json
tex-vto audit examples/sample_paper.tex --max-pages 6

# Step 3: Render ALL physical pages (+ optional stitched sheet) for visual review
tex-vto render main.pdf --out-dir .vto_pages --dpi 150 --sheet

# Step 4: Rollback immediately if integrity fails or page k+1 regresses
tex-vto rollback examples/ --tag before-pass-1
```

Why `tex-vto lock` does not false-alarm on normal layout edits: before hashing scientific numbers, it explicitly strips LaTeX preamble commands and typographic layout dimensions (`\vspace{-2pt}`, `width=0.88\linewidth`, `\setlength`, `pt/mm/cm/em`), while strictly locking every scientific value, equation block, citation key, cross-reference, heading, and `.bbl` hash.

### 3. Pre-Validate Scientific Figure Blueprints (`fig-spec`)

```bash
# Scaffold a Phase 0 blueprint
fig-spec init --out my_fig1.json --id fig1 --role architecture --width-mm 170

# Run 8 deterministic anti-rework checks (printed font >= 7pt, de-boxing, raw-LaTeX leaks, boundary cases)
fig-spec validate examples/sample_fig_spec.json

# Compile a clean Planner -> Stylist handoff brief for your diagram builder agent
fig-spec prompt examples/sample_fig_spec.json --out fig1_brief.md
```

---

## Portable Agent Skills

Ready-to-use `SKILL.md` files live under [`skills/`](skills/) and work across **Claude Code, Codex, Gemini CLI, Antigravity, OpenCode, and Cursor**:

- [`skills/ctx-slim/SKILL.md`](skills/ctx-slim/SKILL.md) — Pipe large logs into `ctx-index` and persist `/compact` notes.
- [`skills/latex-vto-loop/SKILL.md`](skills/latex-vto-loop/SKILL.md) — Enforce the 5-category VTO visual loop, integrity lock, and rollback discipline.
- [`skills/figure-blueprint/SKILL.md`](skills/figure-blueprint/SKILL.md) — Require a validated Phase 0 blueprint before drawing diagrams.

Copy any folder under `skills/` into your agent's skill directory (e.g., `~/.agents/skills/` or `.claude/skills/`).

---

## Security & Design Principles

- **Zero Shell Execution in `ctx-index`**: Unlike hook-hijacking plugins that wrap arbitrary command execution with credential passthrough, `ctx-index` only reads files or `stdin` and writes to a local SQLite database (`~/.cache/research-agent-kit/ctx_index.db`). Your existing `PreToolUse` / security guardrails remain 100% intact.
- **Zero Telemetry & Offline-First**: No outbound network requests, no API keys required, runs completely offline.
- **Auditable Single-File Modules**: Every tool is ~300–400 lines of readable standard-library Python with unit tests (`python3 -m unittest discover -s tests -v`).

---

## Roadmap

- [ ] Optional Rust drop-in backend (`rusqlite` / `tantivy`) sharing the exact `ctx_index.db` v1 schema for GB-scale cross-workspace memory indexing.
- [ ] Built-in LaTeX margin-ink bounding-box probe via `pdftoppm` pixel projection to catch invisible margin infringement.
- [ ] Extended `fig-spec` archetype library with concrete SVG/PPTX starter templates.

---

## License

MIT License — see [LICENSE](LICENSE).
