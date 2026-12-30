---
name: latex-vto-loop
description: "Vision-in-the-loop LaTeX typesetting & content-integrity loop (`tex-vto`): freeze citations/numbers/equations before tightening page budgets, audit logs against 5 visual defect categories, inspect all rendered pages, and rollback regressions."
---

# Vision-in-the-Loop LaTeX Typesetting (`tex-vto`)

Use this closed loop during conference page-budget tightening, float adjustments, or template migration.

## Workflow

1. **Lock scientific content & snapshot BEFORE layout edits**:
   ```bash
   tex-vto lock main.tex --out .vto_lock.json
   tex-vto snapshot . --tag before-pass-1
   ```
2. **Apply narrow layout edits** (float placement, table spacing, figure width—never silently delete scientific claims, citations, equations, or numbers).
3. **Recompile and run deterministic integrity, log, pixel-margin & `.bbl` audits**:
   ```bash
   tex-vto check-integrity main.tex --lock .vto_lock.json
   tex-vto audit main.tex --pdf main.pdf --max-pages 8
   tex-vto margin-check main.pdf --preset ieee-icme --review-mode
   # Optional for paired EN/CN builds:
   tex-vto bbl-diff main.bbl main_cn.bbl
   ```
4. **Render ALL physical pages and visually inspect every page** against the 5-category VTO taxonomy (float proximity, column balance/voids, overflow, widows/orphans, template fidelity):
   ```bash
   tex-vto render main.pdf --out-dir .vto_pages --dpi 150 --sheet
   ```
5. **Keep / Modify / Rollback**:
   - **Keep** only if integrity passes AND no downstream page regressed.
   - **Rollback** immediately on any integrity failure or cascading page regression:
     ```bash
     tex-vto rollback . --tag before-pass-1
     ```
