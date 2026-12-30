# research-agent-kit

**面向 AI 科研与工程 Agent 的零依赖 Python CLI 工具箱、Stdio MCP Server 与跨平台便携 Skills。**

[English](README.md) | [中文说明](README_zh.md)

[![CI](https://github.com/Cybing521/research-agent-kit/actions/workflows/ci.yml/badge.svg)](https://github.com/Cybing521/research-agent-kit/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/Cybing521/research-agent-kit?display_name=tag)](https://github.com/Cybing521/research-agent-kit/releases)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![Zero Dependencies](https://img.shields.io/badge/dependencies-zero%20(stdlib%20only)-brightgreen.svg)](#安装与免克隆试跑)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

<p align="center">
  <img src="assets/overview.svg" alt="research-agent-kit 架构总览" width="100%"/>
</p>

## 解决什么痛点

在使用 **Codex、Claude Code、Gemini CLI、Antigravity、OpenCode、Cursor** 等自主 Agent 进行开发与顶会论文写作时，最常见三类返工与风险：

1. **长日志撑爆上下文 & 第三方沙箱越权**：构建日志、单测输出和长网页动辄几十 KB 到十几 MB，迅速撑爆上下文并触发 `/compact` 失忆；但直接装带 Shell 执行与凭据透传的第三方 MCP 插件，又容易绕过本机安全护栏。
2. **盲调 LaTeX 压页数导致静默篡改或隐形页边距违规**：为了卡 6 页/8 页硬限，Agent 常出现“修好了第 3 页溢行、却把第 5 页顶出大片留白”，或滥用负 `\parskip` 把墨迹挤进顶会官方页边距（`.log` 根本不报错），甚至偷偷删改数字、公式或引用。
3. **直接写代码/生图画 Fig 1 反复返工**：跳过前置结构提炼直接画图，容易产出满屏方框堆字、缩进双栏后印刷字号不足 `7 pt`、缺失边界条件分支或夹带原始 LaTeX 符号的废图。

`research-agent-kit` 将这些高频环节沉淀为 **4 个纯标准库 Python 入口 + 3 个跨平台便携 `SKILL.md`**，做到**零外部依赖、零 Shell 越权执行、零遥测**。

## 核心工具

| 工具 | 核心职责 | 关键特性 |
|---|---|---|
| **`ctx-index`** | 本地大日志检索与跨 `/compact` 记忆 | 纯标准库 SQLite FTS5 + BM25；**中英文双语切词**（CJK 二元 + 标识符拆分）；支持管道 `stdin` 仅返摘要；`note/recall` 防压缩失忆；内置 `bench` 自测 |
| **`ctx-index-mcp`** | 零依赖 Stdio MCP Server | 纯标准库 JSON-RPC 2.0 暴露 `ctx_ingest_file` / `ctx_ingest_text` / `ctx_query` / `ctx_note` / `ctx_recall` / `ctx_list`，内置敏感凭据文件名拒读守卫 |
| **`tex-vto`** | LaTeX 视觉排版闭环与内容/边距门禁 | 6 维科学内容指纹锁（自动剥离排版尺寸参数）；`.log` 五类缺陷审计；**纯标准库 PGM 像素级 `margin-check`**（内置 IEEE/NeurIPS/CVPR/ICLR/ACM 预设，无需 Pillow）；`bbl-diff` 双语引用序校验；`snapshot`/`rollback` 一键回滚 |
| **`fig-spec`** | 科研配图 Phase 0 前置规划与防返工门控 | `Context Enricher` + `Caption Sharpener` + 按视觉布局拓扑检索标杆；**Planner 黑白骨架与 Stylist 配色解耦**；自动核算印刷有效字号（`>= 7.0 pt`）、去框化比例与边界条件 |

## 安装与免克隆试跑

仅依赖 **Python 3.10+**（标准库内置 SQLite FTS5），无任何强制第三方包。

```bash
# 方式一：使用 uvx 免克隆一键试跑
uvx --from git+https://github.com/Cybing521/research-agent-kit ctx-index --help

# 方式二：本地可编辑安装
git clone https://github.com/Cybing521/research-agent-kit.git
cd research-agent-kit
pip install -e .
```

可选增强：
- 安装 `poppler`（macOS: `brew install poppler` / Linux: `apt install poppler-utils`）以启用 `tex-vto margin-check`、`tex-vto render` 与 PDF 页数/字体检测；
- 安装 `Pillow`（`pip install -e ".[sheet]"`）仅用于 `tex-vto render --sheet` 拼装联系图（`margin-check` 本身**不需要 Pillow**）。

## MCP 一键接入（`ctx-index-mcp`）

在 **Claude Code、Codex、Cursor、Antigravity、OpenCode** 的 MCP 配置中加入下方片段，即可获得本地 FTS5 索引与跨压缩召回能力，无需 Node 环境且不引入任意命令执行面：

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

## 30 秒快速上手与实测基准

### 1. 大日志检索与实测基准（`ctx-index`）

```bash
ctx-index ingest examples/sample_build.log --key build-1 --kind log
ctx-index query "显存 梯度跟踪" --source build-1
ctx-index note --session paper-a --tag metric "基线模型 ViT-B 在 Split-A 达到 86.6%"
ctx-index recall "ViT 基线 86.6" --session paper-a
ctx-index bench --size-mb 2.0 --queries 20
```

**本机实测基准（Apple Silicon，Python 标准库 SQLite FTS5）**：

| 中英混合日志体量 | 行数 -> 分块数 | 建库耗时 | BM25 查询 p50 / p95 | 平均返回大小 | 上下文压缩率 |
|---|---:|---:|---:|---:|---:|
| **2.0 MB** | 39,566 -> 4,946 | 352.0 ms (5.68 MB/s) | **5.55 ms** / 7.14 ms | 794 B | **99.962%** |
| **10.0 MB** | 197,846 -> 24,731 | 1,866.4 ms (5.36 MB/s) | **27.17 ms** / 29.00 ms | 794 B | **99.992%** |

> **面向未来平滑演进 Rust**：底层使用标准 SQLite 3 + FTS5 表结构（`PRAGMA user_version = 1` + WAL，零 Python 专属序列化）。10 MB 级单会话日志纯标准库已达毫秒级；若未来跨全仓归档膨胀至 GB 级，可直接用 Rust（`rusqlite`）原位替换同一 CLI 并直接读取现有 `.db` 文件。

### 2. LaTeX 内容锁、页边距像素探针与回滚（`tex-vto`）

```bash
tex-vto lock examples/sample_paper.tex --out .vto_lock.json
tex-vto snapshot examples/ --tag before-pass-1
# 排版微调并重编译后：
tex-vto check-integrity examples/sample_paper.tex --lock .vto_lock.json
tex-vto audit examples/sample_paper.tex --max-pages 6
tex-vto margin-check main.pdf --preset ieee-icme
# 含页外审稿行号的盲审稿可加 --review-mode 屏蔽外侧行号条带：
tex-vto margin-check main.pdf --preset ieee-icme --review-mode
tex-vto bbl-diff main.bbl main_cn.bbl
tex-vto render main.pdf --out-dir .vto_pages --dpi 150 --sheet
tex-vto rollback examples/ --tag before-pass-1
```

### 3. 科研配图 Phase 0 蓝图门控（`fig-spec`）

```bash
fig-spec init --out my_fig1.json --id fig1 --role architecture --width-mm 170
fig-spec validate examples/sample_fig_spec.json
fig-spec prompt examples/sample_fig_spec.json --out fig1_brief.md
```

## 便携 Agent Skills

[`skills/`](skills/) 内置 3 个跨平台即插即用 Skill：
- [`skills/ctx-slim/SKILL.md`](skills/ctx-slim/SKILL.md)
- [`skills/latex-vto-loop/SKILL.md`](skills/latex-vto-loop/SKILL.md)
- [`skills/figure-blueprint/SKILL.md`](skills/figure-blueprint/SKILL.md)

## 开源协议

MIT License，详见 [LICENSE](LICENSE)。
