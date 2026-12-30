#!/usr/bin/env python3
"""fig-spec — Phase 0 Structured Scientific Figure Blueprint & Legibility Gate.

Zero external dependencies (Python 3.10+ standard library).
Enforces pre-plot context enrichment, structural-archetype exemplar retrieval,
Planner/Stylist separation, de-boxing audits, and printed effective font-size
checks before any SVG/PPTX/code rendering starts.

Subcommands:
    init      Scaffold a structured Phase 0 figure blueprint JSON
    validate  Audit blueprint against 8 anti-rework & legibility rules
    prompt    Compile a validated blueprint into a Planner->Stylist handoff brief
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

VALID_ROLES = {"teaser", "architecture", "mechanism", "empirical"}
VALID_CARRIERS = {"pptx-first", "svg-first", "hybrid-svg-in-pptx", "code-from-csv"}
VALID_PRIMITIVES = {
    "layer_slab",
    "tensor_grid",
    "masked_slots",
    "vector_verb",
    "scene_asset",
    "mini_plot",
    "graph_node",
    "sequence_strip",
    "opaque_box",
}
VALID_EDGE_KINDS = {"inference_flow", "training_only", "stop_gradient", "geometric_op", "data_link"}

ARCHETYPE_RECOMMENDATIONS: dict[str, list[str]] = {
    "failure_vs_solution_teaser": [
        "Left: concrete failure case on real sample -> Right: proposed mechanism + mini frozen-CSV quantitative gain.",
        "Keep 50%+ open white space; avoid grey backdrop frames around panels.",
    ],
    "layered_encoder_stack": [
        "Draw countable layered slabs along depth; distinguish frozen vs trainable via fill + direct label.",
        "Keep inference forward spine unbroken; attach training-only losses outside the main path.",
    ],
    "gated_cross_modal_flow": [
        "Align paired modality strips vertically/horizontally; draw gating/masking explicitly on aligned slots.",
        "Annotate exact branch exit or empty-mask fallback right at the gate.",
    ],
    "masked_slot_selection": [
        "Preserve slot order before and after filtering; explicitly cross out dropped slots and show denominator.",
    ],
    "geometric_vector_proof": [
        "Draw projection brackets, right-angle marks, and tip-to-tail residuals with distinct arrow styles from dataflow.",
    ],
    "bio_panoramic_mechanism": [
        "Single seamless #FFFFFF text-free panoramic visual base + borderless vector callouts (1-3 words each).",
    ],
    "multi_panel_empirical": [
        "Neutral baseline curves/bars + single focal highlight color (70-20-10 hierarchy); shared axes across aligned panels.",
    ],
}

RAW_TOKEN_RE = re.compile(r"(\\[a-zA-Z]+|\$\$|->|<-|_\{|\^\{)")


def default_carrier_for_role(role: str) -> str:
    return {
        "teaser": "pptx-first",
        "architecture": "svg-first",
        "mechanism": "hybrid-svg-in-pptx",
        "empirical": "code-from-csv",
    }.get(role, "svg-first")


def default_archetype_for_role(role: str) -> str:
    return {
        "teaser": "failure_vs_solution_teaser",
        "architecture": "layered_encoder_stack",
        "mechanism": "bio_panoramic_mechanism",
        "empirical": "multi_panel_empirical",
    }.get(role, "layered_encoder_stack")


def scaffold_spec(
    figure_id: str = "fig1",
    role: str = "architecture",
    placed_width_mm: float = 170.0,
) -> dict[str, Any]:
    if role not in VALID_ROLES:
        raise ValueError(f"Unsupported role '{role}'; choose from {sorted(VALID_ROLES)}")
    placed_in = round(placed_width_mm / 25.4, 2)
    carrier = default_carrier_for_role(role)
    archetype = default_archetype_for_role(role)
    return {
        "schema_version": 1,
        "figure_id": figure_id,
        "narrative_role": role,
        "structural_archetype": archetype,
        "carrier": carrier,
        "context_enricher": {
            "core_claim": "One concise sentence stating the single takeaway of this figure.",
            "question_answered": "What exact reviewer question does this figure prove?",
            "inputs": ["Raw input or baseline specimen"],
            "decisive_transformation": "Core mechanism/operation distinguishing our method",
            "outputs": ["Final prediction, metric gain, or verified structure"],
        },
        "caption_sharpener": {
            "headline_sentence": "Overview of our method showing how X resolves Y.",
            "symbol_glossary": {"tau": "gating threshold"},
            "offloaded_to_caption": [
                "Move hyperparameter tables, long caveats, and implementation footnotes out of the figure into caption."
            ],
        },
        "structural_retriever": {
            "selection_criterion": "Matched by visual topology (layout & transformation structure), not topic keywords.",
            "reference_exemplars": [
                {
                    "source": "Venue Year Oral Fig. 1 (e.g., NeurIPS/CVPR exemplar)",
                    "borrowed_layout_rule": "Left-to-right inference spine with training loss branched above",
                }
            ],
        },
        "canvas": {
            "placed_width_mm": placed_width_mm,
            "canvas_width_in": placed_in,
            "min_font_pt": 7.5,
            "min_box_fraction": 0.24,
            "longest_label_chars": 24,
        },
        "planner_topology": {
            "nodes": [
                {"id": "input_seq", "label": "Input Tokens", "primitive": "sequence_strip", "lane": "shared"},
                {"id": "backbone", "label": "Frozen Encoder", "primitive": "layer_slab", "lane": "inference"},
                {"id": "gate_op", "label": "Masked Pooling", "primitive": "masked_slots", "lane": "inference"},
                {"id": "aux_loss", "label": "Alignment Loss", "primitive": "vector_verb", "lane": "training"},
            ],
            "edges": [
                {"from": "input_seq", "to": "backbone", "kind": "inference_flow", "label": ""},
                {"from": "backbone", "to": "gate_op", "kind": "inference_flow", "label": ""},
                {"from": "gate_op", "to": "aux_loss", "kind": "training_only", "label": "train"},
            ],
            "boundary_cases": [
                {
                    "condition": "Empty valid mask (|V| = 0) or exact threshold (= tau)",
                    "expected_path": "Fallback to mean-pooled anchor token; branch exit annotated directly on gate.",
                }
            ],
        },
        "stylist_plan": {
            "background": "#FFFFFF",
            "monochrome_first_required": True,
            "font_family": "Times New Roman",
            "math_font": "STIX",
            "semantic_palette": [
                {"hex": "#4B5563", "meaning": "Frozen baseline path", "grayscale_cue": "dashed outline + light gray fill"},
                {"hex": "#1D4ED8", "meaning": "Proposed trainable branch", "grayscale_cue": "solid thick stroke + filled marker"},
            ],
            "no_decorative_gradients": True,
            "no_text_shadows": True,
        },
    }


def validate_spec(spec: dict[str, Any]) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []

    role = str(spec.get("narrative_role") or "")
    carrier = str(spec.get("carrier") or "")
    archetype = str(spec.get("structural_archetype") or "")

    if role not in VALID_ROLES:
        errors.append(f"Invalid narrative_role '{role}'; expected one of {sorted(VALID_ROLES)}.")
    if carrier not in VALID_CARRIERS:
        errors.append(f"Invalid carrier '{carrier}'; expected one of {sorted(VALID_CARRIERS)}.")
    if role == "empirical" and carrier != "code-from-csv":
        errors.append("Empirical quantitative plots MUST use carrier 'code-from-csv' (never image generation or manual boxes).")

    # 1. Context enricher completeness
    ctx = spec.get("context_enricher") or {}
    for field in ("core_claim", "question_answered", "decisive_transformation"):
        val = str(ctx.get(field) or "").strip()
        if not val or len(val) < 8:
            errors.append(f"context_enricher.{field} is missing or too vague.")

    # 2. Structural retriever check
    ret = spec.get("structural_retriever") or {}
    if not (ret.get("reference_exemplars") or []):
        warnings.append("structural_retriever.reference_exemplars is empty; pick 1-3 layout-matched exemplars before sketching.")

    # 3. Printed legibility math
    canvas = spec.get("canvas") or {}
    placed_mm = float(canvas.get("placed_width_mm") or 0)
    canvas_in = float(canvas.get("canvas_width_in") or 0)
    min_pt = float(canvas.get("min_font_pt") or 0)
    box_frac = float(canvas.get("min_box_fraction") or 0)
    max_chars = int(canvas.get("longest_label_chars") or 0)

    placed_in = placed_mm / 25.4 if placed_mm > 0 else 0.0
    effective_pt = (min_pt * (placed_in / canvas_in)) if (placed_in > 0 and canvas_in > 0) else 0.0
    box_cap_pt = (129.6 * box_frac * placed_in / max_chars) if (placed_in > 0 and box_frac > 0 and max_chars > 0) else None

    if placed_mm <= 0 or canvas_in <= 0:
        errors.append("canvas.placed_width_mm and canvas.canvas_width_in must be positive numbers.")
    else:
        if effective_pt < 7.0:
            errors.append(
                f"Printed min font size is {effective_pt:.2f} pt (< 7.0 pt floor). "
                f"Shrink canvas_width_in toward {placed_in:.2f} in or raise min_font_pt."
            )
        if box_cap_pt is not None and box_cap_pt < 7.0:
            warnings.append(
                f"Longest label ({max_chars} chars in {box_frac:.0%} width) caps readable size near {box_cap_pt:.2f} pt (< 7.0 pt); "
                "shorten/wrap the label or widen the band."
            )

    # 4. Planner topology, de-boxing & label hygiene
    topo = spec.get("planner_topology") or {}
    nodes = topo.get("nodes") or []
    edges = topo.get("edges") or []
    node_ids: set[str] = set()
    opaque_count = 0

    for n in nodes:
        nid = str(n.get("id") or "").strip()
        label = str(n.get("label") or "").strip()
        prim = str(n.get("primitive") or "").strip()
        if not nid:
            errors.append("Found a node without an 'id'.")
        elif nid in node_ids:
            errors.append(f"Duplicate node id '{nid}'.")
        else:
            node_ids.add(nid)
        if prim not in VALID_PRIMITIVES:
            errors.append(f"Node '{nid}' uses unknown primitive '{prim}'.")
        if prim == "opaque_box":
            opaque_count += 1
        if RAW_TOKEN_RE.search(label):
            errors.append(f"Node '{nid}' label leaks raw LaTeX/code token: '{label}'. Use clean Unicode/TSPAN symbols.")
        if len(label) > 45 or len(label.split()) > 7:
            warnings.append(f"Node '{nid}' label is dense ('{label}'); trim to <=5 words and move details to caption.")

    if role in ("architecture", "teaser") and len(nodes) >= 3 and (opaque_count / len(nodes)) > 0.5:
        warnings.append(
            f"De-boxing alert: {opaque_count}/{len(nodes)} nodes are generic 'opaque_box'. "
            "Replace with domain primitives (layer_slab, tensor_grid, masked_slots, vector_verb)."
        )

    edge_kinds_seen: set[str] = set()
    for e in edges:
        src = str(e.get("from") or "")
        dst = str(e.get("to") or "")
        kind = str(e.get("kind") or "")
        lbl = str(e.get("label") or "")
        if src not in node_ids:
            errors.append(f"Edge references missing source node '{src}'.")
        if dst not in node_ids:
            errors.append(f"Edge references missing target node '{dst}'.")
        if kind not in VALID_EDGE_KINDS:
            errors.append(f"Edge {src}->{dst} has invalid kind '{kind}'.")
        edge_kinds_seen.add(kind)
        if lbl and RAW_TOKEN_RE.search(lbl):
            errors.append(f"Edge {src}->{dst} label leaks raw token: '{lbl}'.")

    if "inference_flow" in edge_kinds_seen and ({"training_only", "stop_gradient"} & edge_kinds_seen):
        unlaned = [n.get("id") for n in nodes if not str(n.get("lane") or "").strip()]
        if unlaned:
            warnings.append(f"Mixed inference/training edges detected, but nodes lack explicit 'lane': {unlaned}")

    # 5. Boundary-case walkthrough gate
    bcs = topo.get("boundary_cases") or []
    if role != "empirical" and not bcs:
        errors.append("planner_topology.boundary_cases is empty; specify >=1 concrete edge case (e.g., = tau or |V|=0).")

    # 6. Stylist plan (single-meaning color + grayscale redundancy)
    stylist = spec.get("stylist_plan") or {}
    bg = str(stylist.get("background") or "").upper()
    if bg not in ("#FFFFFF", "#FFF", "WHITE"):
        warnings.append(f"Background is '{bg}'; prefer pure '#FFFFFF' for publication figures.")
    palette = stylist.get("semantic_palette") or []
    if len(palette) > 4:
        warnings.append(f"Semantic palette has {len(palette)} colors (>4); trim to <=3-4 accents for 70-20-10 hierarchy.")
    for idx, swatch in enumerate(palette):
        if not str(swatch.get("meaning") or "").strip():
            errors.append(f"stylist_plan.semantic_palette[{idx}] lacks an exact single-meaning semantic phrase.")
        if not str(swatch.get("grayscale_cue") or "").strip():
            warnings.append(f"stylist_plan.semantic_palette[{idx}] lacks a grayscale redundancy cue (line style/hatch/marker).")

    return {
        "passed": len(errors) == 0,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
        "metrics": {
            "placed_width_in": round(placed_in, 2),
            "effective_printed_pt": round(effective_pt, 2),
            "box_fit_ceiling_pt": round(box_cap_pt, 2) if box_cap_pt is not None else None,
            "node_count": len(nodes),
            "opaque_box_ratio": round(opaque_count / len(nodes), 2) if nodes else 0.0,
        },
        "archetype_guidance": ARCHETYPE_RECOMMENDATIONS.get(archetype, []),
    }


def compile_handoff_prompt(spec: dict[str, Any], report: dict[str, Any]) -> str:
    ctx = spec.get("context_enricher") or {}
    cap = spec.get("caption_sharpener") or {}
    ret = spec.get("structural_retriever") or {}
    topo = spec.get("planner_topology") or {}
    stylist = spec.get("stylist_plan") or {}
    canvas = spec.get("canvas") or {}

    lines = [
        f"# Figure Handoff Brief: {spec.get('figure_id', 'fig')}",
        "",
        "## Phase 0 — Locked Message & Carrier",
        f"- **Role / Archetype**: `{spec.get('narrative_role')}` / `{spec.get('structural_archetype')}`",
        f"- **Primary Carrier**: `{spec.get('carrier')}`",
        f"- **Core Claim**: {ctx.get('core_claim', '')}",
        f"- **Question Answered**: {ctx.get('question_answered', '')}",
        f"- **Decisive Transformation**: {ctx.get('decisive_transformation', '')}",
        f"- **Placed Width**: {canvas.get('placed_width_mm')} mm (effective min font: {report['metrics']['effective_printed_pt']} pt)",
        "",
        "## Structural Exemplars (Matched by Topology)",
    ]
    for ex in ret.get("reference_exemplars") or []:
        lines.append(f"- `{ex.get('source', '')}`: {ex.get('borrowed_layout_rule', '')}")

    lines.extend(["", "## Gate 1 — Planner Monochrome Topology (Draw Skeleton Before Color)", "### Nodes"])
    for n in topo.get("nodes") or []:
        lines.append(f"- `{n['id']}` — **{n['label']}** (`{n['primitive']}`, lane=`{n.get('lane', 'shared')}`)")
    lines.append("### Edges")
    for e in topo.get("edges") or []:
        lbl = f" [{e['label']}]" if e.get("label") else ""
        lines.append(f"- `{e['from']}` -> `{e['to']}` (`{e['kind']}`){lbl}")
    lines.append("### Mandatory Boundary-Case Walkthrough")
    for bc in topo.get("boundary_cases") or []:
        lines.append(f"- If `{bc.get('condition')}`: {bc.get('expected_path')}")

    lines.extend(["", "## Gate 2 — Stylist Spec (Apply Only After Monochrome Squint Passes)"])
    lines.append(f"- Canvas: `{stylist.get('background', '#FFFFFF')}`, Font: `{stylist.get('font_family', 'Times New Roman')}` + `{stylist.get('math_font', 'STIX')}`")
    for sw in stylist.get("semantic_palette") or []:
        lines.append(f"- `{sw.get('hex')}` = **{sw.get('meaning')}** (grayscale cue: {sw.get('grayscale_cue')})")

    lines.extend(["", "## Caption Sharpener (Keep Offloaded Details Out of Figure)"])
    lines.append(f"- Headline: {cap.get('headline_sentence', '')}")
    for note in cap.get("offloaded_to_caption") or []:
        lines.append(f"- Offload: {note}")
    return "\n".join(lines) + "\n"


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="fig-spec", description="Phase 0 Structured Scientific Figure Blueprint & Legibility Gate")
    sub = p.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init", help="Scaffold a structured Phase 0 figure blueprint JSON")
    p_init.add_argument("--out", type=Path, required=True)
    p_init.add_argument("--id", dest="figure_id", default="fig1")
    p_init.add_argument("--role", choices=sorted(VALID_ROLES), default="architecture")
    p_init.add_argument("--width-mm", type=float, default=170.0)

    p_val = sub.add_parser("validate", help="Validate a figure blueprint against 8 anti-rework rules")
    p_val.add_argument("spec", type=Path)
    p_val.add_argument("--json", action="store_true")

    p_pr = sub.add_parser("prompt", help="Compile a blueprint into a Planner->Stylist handoff brief")
    p_pr.add_argument("spec", type=Path)
    p_pr.add_argument("--out", type=Path, default=None)

    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.cmd == "init":
            data = scaffold_spec(figure_id=args.figure_id, role=args.role, placed_width_mm=args.width_mm)
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            print(f"CREATED {args.out} (role={args.role}, carrier={data['carrier']}, width={args.width_mm}mm)")
            return 0

        if args.cmd == "validate":
            spec = json.loads(args.spec.read_text(encoding="utf-8"))
            res = validate_spec(spec)
            if args.json:
                print(json.dumps(res, indent=2, ensure_ascii=False))
            else:
                status = "PASS" if res["passed"] else "FAIL"
                m = res["metrics"]
                print(
                    f"[{status}] {args.spec.name} | effective_pt={m['effective_printed_pt']} pt | "
                    f"box_cap={m['box_fit_ceiling_pt']} pt | opaque_ratio={m['opaque_box_ratio']} | "
                    f"errors={res['error_count']} warnings={res['warning_count']}"
                )
                for e in res["errors"]:
                    print(f"  ERROR: {e}")
                for w in res["warnings"]:
                    print(f"  WARN:  {w}")
            return 0 if res["passed"] else 1

        if args.cmd == "prompt":
            spec = json.loads(args.spec.read_text(encoding="utf-8"))
            res = validate_spec(spec)
            if not res["passed"]:
                print(f"ERROR: Blueprint failed validation ({res['error_count']} error(s)); run 'fig-spec validate' first.", file=sys.stderr)
                for e in res["errors"]:
                    print(f"  - {e}", file=sys.stderr)
                return 1
            md = compile_handoff_prompt(spec, res)
            if args.out:
                args.out.parent.mkdir(parents=True, exist_ok=True)
                args.out.write_text(md, encoding="utf-8")
                print(f"WROTE {args.out}")
            else:
                print(md)
            return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
