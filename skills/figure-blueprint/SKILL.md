---
name: figure-blueprint
description: "Pre-plot structured blueprint gate (`fig-spec`) for scientific figures: distill raw prose into I/O topology, retrieve layout-matched exemplars, separate Planner (monochrome skeleton) from Stylist (single-meaning palette), and check printed font legibility (>= 7 pt)."
---

# Phase 0 Scientific Figure Blueprint (`fig-spec`)

Run this gate **before** writing SVG/PPTX/Python plotting code or prompting an image generator.

## Workflow

1. **Scaffold a structured Phase 0 blueprint**:
   ```bash
   fig-spec init --out fig1_spec.json --id fig1 --role architecture --width-mm 170
   ```
2. **Fill the three decoupled planning blocks**:
   - **Context Enricher**: 1-sentence core claim, exact question answered, and `inputs -> decisive_transformation -> outputs`.
   - **Structural Retriever**: pick 1–3 venue exemplars by **visual layout topology** (not merely paper topic).
   - **Planner Topology vs. Stylist Plan**: prefer domain primitives (`layer_slab`, `tensor_grid`, `masked_slots`, `vector_verb`) over generic `opaque_box` stacks; include at least one concrete boundary case (`= tau`, `|V| = 0`); bind each accent color to one exact semantic phrase plus a grayscale cue.
3. **Validate legibility & anti-rework rules** (enforces printed min font `>= 7.0 pt`, zero raw LaTeX/code leaks, de-boxing audit, and carrier rules):
   ```bash
   fig-spec validate fig1_spec.json
   ```
4. **Compile the clean handoff brief** for the builder agent:
   ```bash
   fig-spec prompt fig1_spec.json --out fig1_brief.md
   ```
