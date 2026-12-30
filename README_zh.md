# research-agent-kit

**面向 AI 科研与工程 Agent 的零依赖 Python CLI 工具箱与跨平台便携 Skills。**

[English](README.md) | [中文说明](README_zh.md)

[![CI](https://github.com/Cybing521/research-agent-kit/actions/workflows/ci.yml/badge.svg)](https://github.com/Cybing521/research-agent-kit/actions/workflows/ci.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![Zero Dependencies](https://img.shields.io/badge/dependencies-zero%20(stdlib%20only)-brightgreen.svg)](#安装)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

---

## 解决什么痛点

在使用 **Codex、Claude Code、Gemini CLI、Antigravity、OpenCode、Cursor** 等自主 Agent 进行代码开发与顶会论文写作时，最常见三类返工与风险：

1. **长日志撑爆上下文 & 第三方沙箱越权**：构建日志、单测输出和长网页一次就能灌进几十到几百 KB 噪音，迅速拖爆上下文并触发压缩失忆；但直接安装带 Shell 执行与凭据透传的第三方 MCP 插件，又容易绕过本机安全护栏。
2. **盲调 LaTeX 压页数导致静默篡改或连锁退化**：为了卡 6 页/8 页硬限，Agent 常出现“修好了第 3 页溢行、却把第 5 页顶出大片留白”，甚至偷偷删减数字、公式或引用。
3. **直接写代码/生图画 Fig 1 反复返工**：跳过前置结构提炼直接画图，容易产出满屏方框堆字、缩进双栏后印刷字号不足 `7 pt`、缺失边界条件分支或夹带原始 LaTeX 符号的废图。

`research-agent-kit` 将**本地 SQLite FTS5 上下文瘦身**、**视觉闭环 LaTeX 排版与内容锁（VTO）**以及**Phase 0 结构化科研绘图蓝图**拆解沉淀为 **3 个零外部依赖、纯 Python 标准库、单文件可审计的 CLI 工具 + 跨平台便携 Skills**。

---

## 三大核心模块

| 工具 | 核心职责 | 关键特性 |
|---|---|---|
| **`ctx-index`** | 本地大日志检索与跨 `/compact` 记忆 | 纯标准库 SQLite FTS5 + BM25；**中英文双语分词**（CJK 二元切词 + 标识符拆分）；支持管道 `stdin` 吞吐大日志仅返精简摘要；`note/recall` 防压缩失忆；**零 Shell 执行、零凭据透传、零遥测** |
| **`tex-vto`** | LaTeX 视觉排版闭环与内容完整性锁 | 6 维科学内容指纹锁（引用、标签/交叉引用、自动剥离排版尺寸参数后的科学数值、公式块、章节标题、`.bbl` 哈希）；`.log` 五类缺陷与页数/字体审计；`snapshot/rollback` 防退化秒回滚；`pdftoppm` 全页渲染与联系图拼装 |
| **`fig-spec`** | 科研配图 Phase 0 前置规划与防返工门控 | `Context Enricher` + `Caption Sharpener` + 按视觉布局拓扑检索标杆（`Structural Retriever`）；**Planner 黑白骨架与 Stylist 配色解耦**；自动核算印刷有效字号（`>= 7.0 pt`）、去框化比例、原始符号泄露与边界条件，一键编译标准交接简报 |

---

## 安装

仅依赖 **Python 3.10+**（标准库内置 SQLite FTS5），无任何强制第三方包。

```bash
git clone https://github.com/Cybing521/research-agent-kit.git
cd research-agent-kit
pip install --no-build-isolation --no-deps -e .
```

可选增强依赖：
- 安装 `poppler`（macOS: `brew install poppler` / Linux: `apt install poppler-utils`）以启用 `tex-vto render` 逐页渲染及 `pdfinfo`/`pdffonts` 检测；
- 安装 `Pillow`（`pip install -e ".[sheet]"`）以启用 `tex-vto render --sheet` 多页联系图拼装。

也可以不安装，直接把 `src/research_agent_kit/*.py` 当作单文件脚本运行。

---

## 30 秒快速上手

### 1. 大日志本地索引与中英文 BM25 检索（`ctx-index`）

```bash
# 索引日志文件或直接接管道（仅向 Agent 输出紧凑摘要与高信号异常行）
ctx-index ingest examples/sample_build.log --key build-1 --kind log
# 实测管道用法：pytest -vv 2>&1 | ctx-index ingest - --key pytest-run

# 中英文混合 BM25 检索（自动防标点语法错误）
ctx-index query "CUDA_OUT_OF_MEMORY encoder_block_7" --source build-1
ctx-index query "显存 梯度跟踪" --source build-1

# 在 /compact 压缩会话前存入关键结论，后续随时召回
ctx-index note --session paper-a --tag metric "基线模型 ViT-B 在 Split-A 达到 86.6%"
ctx-index recall "ViT 基线 86.6" --session paper-a
```

> **预留平滑演进 Rust 能力**：`ctx-index` 采用纯标准 SQLite 3 + FTS5 表结构（`PRAGMA user_version = 1` + WAL 模式，无任何 Python 专属序列化）。后续若升级为 GB 级全机跨仓实时索引，可直接用 Rust（`rusqlite`）原位替换同一 CLI 二进制，无缝读取现有 `.db` 数据库与上层 Skill。

### 2. LaTeX 压页内容锁与防退化回滚闭环（`tex-vto`）

```bash
# 第一步：动排版前先锁科学内容指纹并打快照
tex-vto lock examples/sample_paper.tex --out .vto_lock.json
tex-vto snapshot examples/ --tag before-pass-1

# 第二步：调完浮动体/图宽/间距并重编译后，一键核验零篡改 + 审计日志与页数
tex-vto check-integrity examples/sample_paper.tex --lock .vto_lock.json
tex-vto audit examples/sample_paper.tex --max-pages 6

# 第三步：渲染全部物理页（及拼装联系图）交给多模态视觉复验
tex-vto render main.pdf --out-dir .vto_pages --dpi 150 --sheet

# 第四步：若内容锁报错或修好第 k 页导致第 k+1 页退化，立刻一键回滚
tex-vto rollback examples/ --tag before-pass-1
```

### 3. 科研配图 Phase 0 蓝图校验与交接简报（`fig-spec`）

```bash
# 生成 Phase 0 结构化蓝图 JSON
fig-spec init --out my_fig1.json --id fig1 --role architecture --width-mm 170

# 执行 8 项确定性防返工校验（印刷有效字号 >= 7 pt、去框化告警、原始 LaTeX 泄露、边界试走、单义配色）
fig-spec validate examples/sample_fig_spec.json

# 编译为干净的 Planner -> Stylist 绘图交接简报 Markdown
fig-spec prompt examples/sample_fig_spec.json --out fig1_brief.md
```

---

## 便携 Agent Skills

[`skills/`](skills/) 目录内置 3 个即插即用的标准 Skill，可直接复制到任意主流 Agent 的 Skills 目录使用：
- [`skills/ctx-slim/SKILL.md`](skills/ctx-slim/SKILL.md)
- [`skills/latex-vto-loop/SKILL.md`](skills/latex-vto-loop/SKILL.md)
- [`skills/figure-blueprint/SKILL.md`](skills/figure-blueprint/SKILL.md)

---

## 离线测试

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

---

## 开源协议

MIT License，详见 [LICENSE](LICENSE)。
