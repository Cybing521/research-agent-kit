#!/usr/bin/env python3
"""tex-vto — Vision-in-the-Loop LaTeX Typesetting & Content-Integrity Guard.

Zero external dependencies (Python 3.10+ standard library). Uses optional
poppler tools (pdftoppm, pdfinfo, pdffonts) and Pillow when available.

Subcommands:
    lock             Freeze scientific content fingerprint before layout tuning
    check-integrity  Verify layout edits preserved all claims, numbers, math & refs
    audit            Parse .log + PDF metadata for 5-category VTO defects
    margin-check     Pixel-scan rendered pages for margin ink infringement (no Pillow needed)
    bbl-diff         Byte-exact & citation-order diff between two .bbl files (e.g. EN vs CN)
    snapshot         Save a lightweight rollback point for LaTeX sources
    rollback         Restore LaTeX sources to a prior snapshot
    render           Render PDF pages to PNGs (+ optional contact sheet)
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

COMMENT_RE = re.compile(r"(?<!\\)((?:\\\\)*)%.*$", re.M)
INPUT_RE = re.compile(r"\\(?:input|include)\s*\{([^}]+)\}")
DOC_BEGIN_RE = re.compile(r"\\begin\s*\{document\}")
DOC_END_RE = re.compile(r"\\end\s*\{document\}")

CITE_RE = re.compile(
    r"\\(?:cite|citep|citet|citealp|citealt|citeauthor|citeyear|autocite|parencite|textcite|fullcite|footcite)\*?"
    r"(?:\s*\[[^\]]*\])*\s*\{([^}]+)\}"
)
LABEL_RE = re.compile(r"\\label\s*\{([^}]+)\}")
REF_RE = re.compile(r"\\(?:eq|auto|page|v|c|C|name)?ref\*?\s*\{([^}]+)\}")
HEADING_RE = re.compile(
    r"\\(part|chapter|section|subsection|subsubsection|paragraph)\*?(?:\[[^\]]*\])?\s*\{([^}]+)\}"
)

# Strip purely typographic sizing/layout arguments before extracting scientific numbers
LAYOUT_CMD_PATTERNS = [
    re.compile(r"\\(?:vspace|hspace|vskip|hskip|kern|raisebox|lower)\*?\s*\{[^}]*\}"),
    re.compile(r"\\(?:setlength|addtolength|setcounter|addtocounter)\s*\{[^}]*\}\s*\{[^}]*\}"),
    re.compile(r"\\(?:renewcommand|def)\s*\{?\\(?:arraystretch|baselinestretch|tabcolsep)\}?\s*\{[^}]*\}"),
    re.compile(r"\\fontsize\s*\{[^}]*\}\s*\{[^}]*\}"),
    re.compile(r"\\includegraphics\s*(?:\[[^\]]*\])?\s*\{[^}]*\}"),
    re.compile(r"\\resizebox\*?\s*\{[^}]*\}\s*\{[^}]*\}"),
    re.compile(r"\\scalebox\s*\{[^}]*\}(?:\[[^\]]*\])?"),
    re.compile(r"\\(?:multicolumn|multirow)\s*\{[^}]*\}(?:\s*\{[^}]*\})?"),
    re.compile(r"\\(?:cmidrule|cline)\s*(?:\([^)]*\))?\s*\{[^}]*\}"),
    re.compile(r"\\(?:cite[a-z]*|ref|eqref|autoref|cref|Cref|pageref|label|url|href)\*?(?:\[[^\]]*\])*\{[^}]*\}"),
    re.compile(r"\b(?:width|height|scale|trim|angle|page|sep|left|right|top|bottom|margin)\s*=\s*[^,\]]+"),
    re.compile(r"p\{[^}]*\}"),
    re.compile(r"\\begin\s*\{(?:tabular\*?|tabularx|array|minipage)\}(?:\[[^\]]*\])?\{[^}]*\}"),
]

DIMEN_NUM_RE = re.compile(
    r"(?<![A-Za-z0-9_])[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?\s*(?:pt|bp|mm|cm|in|em|ex|sp|dd|cc|px|\\[a-zA-Z]+)\b"
)
SCI_NUMBER_RE = re.compile(
    r"(?<![A-Za-z0-9_\\])[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][-+]?\d+)?%?"
)

MATH_ENV_RE = re.compile(
    r"\\begin\s*\{(equation|align|gather|multline|eqnarray|flalign|alignat)\*?\}(.*?)\\end\s*\{\1\*?\}",
    re.S,
)
DISPLAY_BRACKET_RE = re.compile(r"\\\[(.*?)\\\]", re.S)
INLINE_MATH_RE = re.compile(r"(?<!\\)\$(?!\$)(.+?)(?<!\\)\$", re.S)

OVERFULL_HBOX_RE = re.compile(r"Overfull \\hbox \(([0-9.]+)pt too wide\).*?(?:lines? (\d+(?:--\d+)?))?", re.S)
OVERFULL_VBOX_RE = re.compile(r"Overfull \\vbox \(([0-9.]+)pt too high\)")
UNDERFULL_VBOX_RE = re.compile(r"Underfull \\vbox \(badness (\d+)\)")
UNDEF_CITE_RE = re.compile(r"Citation `([^']+)' on page \S+ undefined")
UNDEF_REF_RE = re.compile(r"Reference `([^']+)' on page \S+ undefined")
MULT_LABEL_RE = re.compile(r"Label `([^']+)' multiply defined")
FLOAT_WARN_RE = re.compile(r"(Float too large for page by [0-9.]+pt|Too many unprocessed floats|`h' float specifier changed to `ht')")

VTO_FIVE_CATEGORY_TAXONOMY = [
    {
        "id": "cat1_floats",
        "name": "Float Placement & Proximity",
        "check": "Figures and tables appear on or right after their first citation; no float pile-ups at the end of the paper.",
    },
    {
        "id": "cat2_balance",
        "name": "Column Balance & Whitespace Voids",
        "check": "No large awkward vertical voids in two-column layouts; final page columns are visually balanced.",
    },
    {
        "id": "cat3_overflow",
        "name": "Margin, Equation & Table Overflow",
        "check": "Zero Overfull hbox > 5 pt clipping margins; equations and wide tables fit cleanly inside column/page bounds.",
    },
    {
        "id": "cat4_breaks",
        "name": "Widows, Orphans & Section Breaks",
        "check": "No standalone headings stranded at column bottom; no single-line widows/orphans split across pages.",
    },
    {
        "id": "cat5_template",
        "name": "Venue Template & Typography Fidelity",
        "check": "Official numbering, margins, font embedding (zero unexpected Type 0C CFF), and strict page budget remain intact.",
    },
]

SNAPSHOT_EXTS = {".tex", ".bib", ".bbl", ".cls", ".sty"}
SNAPSHOT_EXCLUDES = {".git", ".vto_snapshots", "__pycache__", "build", "out", ".venv", "node_modules"}

MARGIN_PRESETS: dict[str, dict[str, float]] = {
    "ieee-icme": {"top": 0.72, "bottom": 1.00, "left": 0.63, "right": 0.63},
    "ieee-trans": {"top": 0.70, "bottom": 0.95, "left": 0.63, "right": 0.63},
    "neurips": {"top": 0.95, "bottom": 0.95, "left": 1.40, "right": 1.40},
    "cvpr": {"top": 0.95, "bottom": 0.95, "left": 0.65, "right": 0.65},
    "iclr": {"top": 0.95, "bottom": 0.95, "left": 1.40, "right": 1.40},
    "acmart": {"top": 0.70, "bottom": 0.90, "left": 0.70, "right": 0.70},
}
BIBITEM_RE = re.compile(r"\\bibitem(?:\[[^\]]*\])?\{([^}]+)\}")


def strip_comments(text: str) -> str:
    return COMMENT_RE.sub(r"\1", text)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def flatten_tex(main_tex: Path) -> tuple[str, list[str]]:
    """Recursively expand \\input and \\include while tracking included files."""
    seen: set[Path] = set()
    included: list[str] = []

    def _load(p: Path) -> str:
        resolved = p.resolve()
        if resolved in seen:
            return ""
        seen.add(resolved)
        included.append(str(p))
        raw = resolved.read_text(encoding="utf-8", errors="replace")
        cleaned = strip_comments(raw)
        out: list[str] = []
        last = 0
        for m in INPUT_RE.finditer(cleaned):
            out.append(cleaned[last : m.start()])
            rel = m.group(1).strip()
            candidate = resolved.parent / (rel if rel.endswith(".tex") else f"{rel}.tex")
            if candidate.is_file():
                out.append(_load(candidate))
            else:
                # Keep marker if unresolved (e.g., generated table macro)
                out.append(m.group(0))
            last = m.end()
        out.append(cleaned[last:])
        return "\n".join(out)

    return _load(main_tex), included


def extract_body(flattened: str) -> str:
    m_start = DOC_BEGIN_RE.search(flattened)
    body = flattened[m_start.end() :] if m_start else flattened
    m_end = DOC_END_RE.search(body)
    return body[: m_end.start()] if m_end else body


def normalize_ws(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def extract_scientific_numbers(body: str) -> Counter[str]:
    text = body
    for pat in LAYOUT_CMD_PATTERNS:
        text = pat.sub(" ", text)
    text = DIMEN_NUM_RE.sub(" ", text)
    nums: Counter[str] = Counter()
    for m in SCI_NUMBER_RE.finditer(text):
        tok = m.group(0).replace(",", "")
        nums[tok] += 1
    return nums


def extract_math_blocks(body: str) -> Counter[str]:
    blocks: Counter[str] = Counter()
    working = body
    for m in MATH_ENV_RE.finditer(working):
        norm = normalize_ws(m.group(2))
        if norm:
            blocks[f"{m.group(1)}:{norm}"] += 1
    working = MATH_ENV_RE.sub(" ", working)

    for m in DISPLAY_BRACKET_RE.finditer(working):
        norm = normalize_ws(m.group(1))
        if norm:
            blocks[f"display:{norm}"] += 1
    working = DISPLAY_BRACKET_RE.sub(" ", working)

    for m in INLINE_MATH_RE.finditer(working):
        norm = normalize_ws(m.group(1))
        if norm:
            blocks[f"inline:{norm}"] += 1
    return blocks


def extract_integrity_fingerprint(main_tex: Path) -> dict[str, Any]:
    flattened, included = flatten_tex(main_tex)
    body = extract_body(flattened)

    cites: Counter[str] = Counter()
    for m in CITE_RE.finditer(body):
        for key in m.group(1).split(","):
            k = key.strip()
            if k:
                cites[k] += 1

    labels = sorted(set(m.group(1).strip() for m in LABEL_RE.finditer(body) if m.group(1).strip()))
    refs: Counter[str] = Counter(m.group(1).strip() for m in REF_RE.finditer(body) if m.group(1).strip())
    headings = [f"{m.group(1)}:{normalize_ws(m.group(2))}" for m in HEADING_RE.finditer(body)]
    numbers = extract_scientific_numbers(body)
    math_blocks = extract_math_blocks(body)

    bbl_path = main_tex.with_suffix(".bbl")
    bbl_sha = sha256_file(bbl_path) if bbl_path.is_file() else None

    return {
        "schema_version": 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "main_tex": main_tex.name,
        "included_count": len(included),
        "citations": dict(sorted(cites.items())),
        "labels": labels,
        "refs": dict(sorted(refs.items())),
        "headings": headings,
        "numbers": dict(sorted(numbers.items())),
        "math_blocks": dict(sorted(math_blocks.items())),
        "bbl_sha256": bbl_sha,
    }


def diff_counters(before: dict[str, int], after: dict[str, int]) -> dict[str, list[dict[str, Any]]]:
    removed: list[dict[str, Any]] = []
    added: list[dict[str, Any]] = []
    changed: list[dict[str, Any]] = []
    all_keys = sorted(set(before) | set(after))
    for k in all_keys:
        b = int(before.get(k, 0))
        a = int(after.get(k, 0))
        if b > 0 and a == 0:
            removed.append({"item": k, "before": b, "after": 0})
        elif b == 0 and a > 0:
            added.append({"item": k, "before": 0, "after": a})
        elif b != a:
            changed.append({"item": k, "before": b, "after": a})
    return {"removed": removed, "added": added, "changed": changed}


def check_integrity(main_tex: Path, lock_data: dict[str, Any]) -> dict[str, Any]:
    current = extract_integrity_fingerprint(main_tex)
    violations: list[dict[str, Any]] = []

    for field in ("citations", "refs", "numbers", "math_blocks"):
        delta = diff_counters(lock_data.get(field, {}), current.get(field, {}))
        if delta["removed"] or delta["added"] or delta["changed"]:
            violations.append({"field": field, **delta})

    old_labels = set(lock_data.get("labels", []))
    new_labels = set(current.get("labels", []))
    if old_labels != new_labels:
        violations.append(
            {
                "field": "labels",
                "removed": sorted(old_labels - new_labels),
                "added": sorted(new_labels - old_labels),
            }
        )

    old_headings = lock_data.get("headings", [])
    new_headings = current.get("headings", [])
    if old_headings != new_headings:
        violations.append(
            {
                "field": "headings",
                "before_count": len(old_headings),
                "after_count": len(new_headings),
                "removed": [h for h in old_headings if h not in new_headings],
                "added": [h for h in new_headings if h not in old_headings],
            }
        )

    old_bbl = lock_data.get("bbl_sha256")
    new_bbl = current.get("bbl_sha256")
    if old_bbl and new_bbl and old_bbl != new_bbl:
        violations.append(
            {
                "field": "bbl_sha256",
                "before": old_bbl,
                "after": new_bbl,
                "note": "Bibliography .bbl changed; verify citation order did not shift.",
            }
        )

    return {
        "passed": len(violations) == 0,
        "violation_count": len(violations),
        "violations": violations,
        "summary": {
            "citations": sum(current["citations"].values()),
            "labels": len(current["labels"]),
            "numbers": sum(current["numbers"].values()),
            "math_blocks": sum(current["math_blocks"].values()),
            "headings": len(current["headings"]),
        },
    }


def inspect_pdf_info(pdf_path: Path) -> dict[str, Any]:
    info: dict[str, Any] = {"exists": pdf_path.is_file(), "pages": None, "type0c_fonts": []}
    if not pdf_path.is_file():
        return info

    if shutil.which("pdfinfo"):
        res = subprocess.run(["pdfinfo", str(pdf_path)], capture_output=True, text=True, timeout=15)
        if res.returncode == 0:
            m = re.search(r"^Pages:\s+(\d+)", res.stdout, re.M)
            if m:
                info["pages"] = int(m.group(1))

    if shutil.which("pdffonts"):
        res = subprocess.run(["pdffonts", str(pdf_path)], capture_output=True, text=True, timeout=15)
        if res.returncode == 0:
            for line in res.stdout.splitlines()[2:]:
                if "Type 0C" in line:
                    info["type0c_fonts"].append(line.split()[0])
    return info


def parse_latex_log(log_path: Path) -> dict[str, Any]:
    if not log_path.is_file():
        return {"exists": False}
    raw = log_path.read_text(encoding="utf-8", errors="replace")

    overfull_severe: list[dict[str, Any]] = []
    overfull_minor: list[dict[str, Any]] = []
    for m in OVERFULL_HBOX_RE.finditer(raw):
        pts = float(m.group(1))
        entry = {"pt": pts, "lines": m.group(2) or "unknown"}
        if pts >= 5.0:
            overfull_severe.append(entry)
        else:
            overfull_minor.append(entry)

    overfull_vbox = [float(m.group(1)) for m in OVERFULL_VBOX_RE.finditer(raw)]
    underfull_vbox_bad = [int(m.group(1)) for m in UNDERFULL_VBOX_RE.finditer(raw) if int(m.group(1)) >= 10000]
    undef_cites = sorted(set(UNDEF_CITE_RE.findall(raw)))
    undef_refs = sorted(set(UNDEF_REF_RE.findall(raw)))
    mult_labels = sorted(set(MULT_LABEL_RE.findall(raw)))
    float_warns = FLOAT_WARN_RE.findall(raw)

    return {
        "exists": True,
        "overfull_hbox_severe": overfull_severe,
        "overfull_hbox_minor_count": len(overfull_minor),
        "overfull_vbox_count": len(overfull_vbox),
        "underfull_vbox_10000_count": len(underfull_vbox_bad),
        "undefined_citations": undef_cites,
        "undefined_references": undef_refs,
        "multiply_defined_labels": mult_labels,
        "float_warnings": float_warns[:20],
    }


def audit_latex(
    main_tex: Path,
    pdf_path: Path | None = None,
    log_path: Path | None = None,
    max_pages: int | None = None,
) -> dict[str, Any]:
    pdf_target = pdf_path or main_tex.with_suffix(".pdf")
    log_target = log_path or main_tex.with_suffix(".log")
    log_report = parse_latex_log(log_target)
    pdf_report = inspect_pdf_info(pdf_target)

    issues: list[str] = []
    if max_pages is not None and pdf_report["pages"] is not None:
        if pdf_report["pages"] > max_pages:
            issues.append(f"PAGE_BUDGET_EXCEEDED: {pdf_report['pages']} pages > max {max_pages}")
    if pdf_report.get("type0c_fonts"):
        issues.append(f"TYPE0C_CFF_FONTS: {', '.join(pdf_report['type0c_fonts'][:5])}")
    if log_report.get("exists"):
        if log_report["overfull_hbox_severe"]:
            issues.append(f"OVERFULL_HBOX_SEVERE: {len(log_report['overfull_hbox_severe'])} occurrence(s) >= 5.0pt")
        if log_report["undefined_citations"]:
            issues.append(f"UNDEFINED_CITATIONS: {', '.join(log_report['undefined_citations'][:10])}")
        if log_report["undefined_references"]:
            issues.append(f"UNDEFINED_REFERENCES: {', '.join(log_report['undefined_references'][:10])}")
        if log_report["multiply_defined_labels"]:
            issues.append(f"MULTIPLY_DEFINED_LABELS: {', '.join(log_report['multiply_defined_labels'][:10])}")

    return {
        "passed": len(issues) == 0,
        "issues": issues,
        "pdf": pdf_report,
        "log": log_report,
        "vto_visual_checklist": VTO_FIVE_CATEGORY_TAXONOMY,
    }


def create_snapshot(tex_dir: Path, tag: str | None = None) -> dict[str, Any]:
    root = tex_dir.resolve()
    snap_name = tag or datetime.now(timezone.utc).strftime("snap-%Y%m%d-%H%M%S")
    snap_root = root / ".vto_snapshots" / snap_name
    if snap_root.exists():
        raise FileExistsError(f"Snapshot already exists: {snap_root}")
    snap_root.mkdir(parents=True)

    files: list[dict[str, str]] = []
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(root)
        if any(part in SNAPSHOT_EXCLUDES for part in rel.parts):
            continue
        if p.suffix.lower() not in SNAPSHOT_EXTS:
            continue
        dest = snap_root / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, dest)
        files.append({"rel": rel.as_posix(), "sha256": sha256_file(p)})

    manifest = {
        "tag": snap_name,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "file_count": len(files),
        "files": files,
    }
    (snap_root / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def rollback_snapshot(tex_dir: Path, tag: str | None = None) -> dict[str, Any]:
    root = tex_dir.resolve()
    base = root / ".vto_snapshots"
    if not base.is_dir():
        raise FileNotFoundError(f"No .vto_snapshots directory under {root}")

    if tag:
        snap_root = base / tag
    else:
        snaps = sorted([d for d in base.iterdir() if d.is_dir() and (d / "manifest.json").is_file()])
        if not snaps:
            raise FileNotFoundError(f"No snapshots found under {base}")
        snap_root = snaps[-1]

    manifest_path = snap_root / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Snapshot manifest missing: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    restored: list[str] = []
    for entry in manifest.get("files", []):
        rel = entry["rel"]
        src = snap_root / rel
        dst = root / rel
        if src.is_file():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            restored.append(rel)

    return {"tag": manifest["tag"], "restored_count": len(restored), "restored_files": restored}


def render_pdf_pages(pdf_path: Path, out_dir: Path, dpi: int = 150, build_sheet: bool = False) -> dict[str, Any]:
    if not pdf_path.is_file():
        raise FileNotFoundError(f"PDF not found: {pdf_path}")
    if not shutil.which("pdftoppm"):
        raise RuntimeError("pdftoppm not found on PATH; install poppler (e.g. brew install poppler)")

    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("page-*.png"):
        old.unlink()

    prefix = out_dir / "page"
    subprocess.run(
        ["pdftoppm", "-png", "-r", str(dpi), str(pdf_path), str(prefix)],
        check=True,
        capture_output=True,
        text=True,
    )
    pages = sorted(out_dir.glob("page-*.png"))
    result: dict[str, Any] = {
        "page_count": len(pages),
        "pages": [str(p) for p in pages],
        "contact_sheet": None,
    }

    if build_sheet and pages:
        try:
            from PIL import Image, ImageDraw  # type: ignore
        except ImportError:
            result["sheet_warning"] = "Pillow not installed; skipped contact sheet (individual PNGs are ready)."
            return result

        imgs = [Image.open(p).convert("RGB") for p in pages]
        cols = min(3, len(imgs))
        rows = math.ceil(len(imgs) / cols)
        thumb_w = 600
        ratio = imgs[0].height / max(imgs[0].width, 1)
        thumb_h = int(thumb_w * ratio)
        pad = 28
        header = 32
        sheet = Image.new("RGB", (cols * (thumb_w + pad) + pad, rows * (thumb_h + header + pad) + pad), (245, 245, 245))
        draw = ImageDraw.Draw(sheet)
        for idx, im in enumerate(imgs):
            r, c = divmod(idx, cols)
            x = pad + c * (thumb_w + pad)
            y = pad + r * (thumb_h + header + pad)
            draw.text((x, y + 6), f"Page {idx + 1}", fill=(30, 30, 30))
            resized = im.resize((thumb_w, thumb_h), Image.Resampling.LANCZOS)
            sheet.paste(resized, (x, y + header))
            draw.rectangle([x, y + header, x + thumb_w, y + header + thumb_h], outline=(180, 180, 180), width=2)
        sheet_path = out_dir / "contact_sheet.png"
        sheet.save(sheet_path)
        result["contact_sheet"] = str(sheet_path)

    return result


def parse_pgm_p5(raw: bytes) -> tuple[int, int, int, memoryview]:
    """Parse binary PGM (P5) grayscale bytes without external image libraries."""
    n = len(raw)
    i = 0
    tokens: list[bytes] = []

    while len(tokens) < 4 and i < n:
        while i < n and raw[i] in b" \t\r\n":
            i += 1
        if i >= n:
            break
        if raw[i : i + 1] == b"#":
            while i < n and raw[i] != 10:
                i += 1
            continue
        start = i
        while i < n and raw[i] not in b" \t\r\n#":
            i += 1
        tokens.append(raw[start:i])

    if len(tokens) < 4 or tokens[0] != b"P5":
        raise ValueError("Expected binary PGM (P5) image data.")
    width, height, maxval = int(tokens[1]), int(tokens[2]), int(tokens[3])
    if maxval > 255:
        raise ValueError(f"Unsupported 16-bit PGM maxval={maxval}")
    # Exactly one whitespace byte separates maxval from raw pixel payload
    if i < n and raw[i] in b" \t\r\n":
        i += 1
    pixels = memoryview(raw)[i : i + width * height]
    if len(pixels) != width * height:
        raise ValueError(f"Truncated PGM pixel buffer: got {len(pixels)}, expected {width * height}")
    return width, height, maxval, pixels


def measure_pgm_margins(
    raw: bytes,
    dpi: int,
    ink_threshold: int = 245,
    ignore_header_in: float = 0.0,
    ignore_footer_in: float = 0.0,
    ignore_left_in: float = 0.0,
    ignore_right_in: float = 0.0,
) -> dict[str, Any]:
    """Measure true ink bounding-box margins in inches from a binary PGM page."""
    width, height, _, pixels = parse_pgm_p5(raw)
    y_start = max(0, int(round(ignore_header_in * dpi)))
    y_end = min(height, height - int(round(ignore_footer_in * dpi)))
    x_start = max(0, int(round(ignore_left_in * dpi)))
    x_end = min(width, width - int(round(ignore_right_in * dpi)))

    min_y: int | None = None
    max_y: int | None = None
    min_x = x_end
    max_x = x_start - 1

    for y in range(y_start, y_end):
        row_off = y * width
        row = pixels[row_off + x_start : row_off + x_end]
        # Fast C-level scan skips blank white rows immediately
        if not row or min(row) >= ink_threshold:
            continue
        if min_y is None:
            min_y = y
        max_y = y
        # Find leftmost ink pixel inside [x_start, x_end)
        limit_left = min_x - x_start
        for lx in range(limit_left):
            if row[lx] < ink_threshold:
                min_x = x_start + lx
                break
        # Find rightmost ink pixel inside [x_start, x_end)
        limit_right = max_x - x_start
        for lx in range(len(row) - 1, limit_right, -1):
            if row[lx] < ink_threshold:
                max_x = x_start + lx
                break

    if min_y is None or max_y is None or max_x < x_start:
        return {
            "blank": True,
            "width_in": round(width / dpi, 3),
            "height_in": round(height / dpi, 3),
            "top_in": None,
            "bottom_in": None,
            "left_in": None,
            "right_in": None,
        }

    return {
        "blank": False,
        "width_in": round(width / dpi, 3),
        "height_in": round(height / dpi, 3),
        "top_in": round(min_y / dpi, 3),
        "bottom_in": round((height - 1 - max_y) / dpi, 3),
        "left_in": round(min_x / dpi, 3),
        "right_in": round((width - 1 - max_x) / dpi, 3),
    }


def check_pdf_margins(
    pdf_path: Path,
    min_top: float,
    min_bottom: float,
    min_left: float,
    min_right: float,
    dpi: int = 150,
    ink_threshold: int = 245,
    ignore_header_in: float = 0.0,
    ignore_footer_in: float = 0.0,
    ignore_left_in: float = 0.0,
    ignore_right_in: float = 0.0,
) -> dict[str, Any]:
    if not pdf_path.is_file():
        raise FileNotFoundError(f"PDF not found: {pdf_path}")
    if not shutil.which("pdftoppm"):
        raise RuntimeError("pdftoppm not found on PATH; install poppler (e.g. brew install poppler)")

    bounds = {"top": min_top, "bottom": min_bottom, "left": min_left, "right": min_right}
    pages_report: list[dict[str, Any]] = []
    violations: list[dict[str, Any]] = []

    with tempfile.TemporaryDirectory() as tmp:
        prefix = Path(tmp) / "p"
        subprocess.run(
            ["pdftoppm", "-gray", "-r", str(dpi), str(pdf_path), str(prefix)],
            check=True,
            capture_output=True,
            text=True,
        )
        pgms = sorted(Path(tmp).glob("p-*.pgm"))
        for idx, pgm in enumerate(pgms, 1):
            m = measure_pgm_margins(
                pgm.read_bytes(),
                dpi=dpi,
                ink_threshold=ink_threshold,
                ignore_header_in=ignore_header_in,
                ignore_footer_in=ignore_footer_in,
                ignore_left_in=ignore_left_in,
                ignore_right_in=ignore_right_in,
            )
            page_viols: list[dict[str, Any]] = []
            if not m["blank"]:
                for side, limit in bounds.items():
                    actual = float(m[f"{side}_in"])
                    if actual < limit:
                        v = {
                            "page": idx,
                            "side": side,
                            "actual_in": actual,
                            "min_in": limit,
                            "shortfall_in": round(limit - actual, 3),
                        }
                        page_viols.append(v)
                        violations.append(v)
            pages_report.append({"page": idx, **m, "violations": page_viols})

    return {
        "passed": len(violations) == 0,
        "pdf": pdf_path.name,
        "dpi": dpi,
        "min_bounds_in": bounds,
        "page_count": len(pages_report),
        "violation_count": len(violations),
        "violations": violations,
        "pages": pages_report,
    }


def diff_bbl_files(bbl_a: Path, bbl_b: Path) -> dict[str, Any]:
    if not bbl_a.is_file():
        raise FileNotFoundError(f"BBL file not found: {bbl_a}")
    if not bbl_b.is_file():
        raise FileNotFoundError(f"BBL file not found: {bbl_b}")

    sha_a = sha256_file(bbl_a)
    sha_b = sha256_file(bbl_b)
    text_a = bbl_a.read_text(encoding="utf-8", errors="replace")
    text_b = bbl_b.read_text(encoding="utf-8", errors="replace")
    keys_a = BIBITEM_RE.findall(text_a)
    keys_b = BIBITEM_RE.findall(text_b)

    first_diff_line = None
    if sha_a != sha_b:
        lines_a = text_a.splitlines()
        lines_b = text_b.splitlines()
        for idx in range(max(len(lines_a), len(lines_b))):
            la = lines_a[idx] if idx < len(lines_a) else "<EOF>"
            lb = lines_b[idx] if idx < len(lines_b) else "<EOF>"
            if la != lb:
                first_diff_line = {"line": idx + 1, "a": la[:160], "b": lb[:160]}
                break

    return {
        "byte_exact": sha_a == sha_b,
        "order_exact": keys_a == keys_b,
        "sha256_a": sha_a,
        "sha256_b": sha_b,
        "bibitem_count_a": len(keys_a),
        "bibitem_count_b": len(keys_b),
        "only_in_a": sorted(set(keys_a) - set(keys_b)),
        "only_in_b": sorted(set(keys_b) - set(keys_a)),
        "first_diff_line": first_diff_line,
    }


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="tex-vto", description="Vision-in-the-Loop LaTeX Typesetting & Content-Integrity Guard")
    sub = p.add_subparsers(dest="cmd", required=True)

    p_lock = sub.add_parser("lock", help="Freeze scientific content fingerprint of main.tex")
    p_lock.add_argument("main_tex", type=Path)
    p_lock.add_argument("--out", type=Path, default=Path(".vto_lock.json"))

    p_chk = sub.add_parser("check-integrity", help="Verify layout edits preserved locked scientific content")
    p_chk.add_argument("main_tex", type=Path)
    p_chk.add_argument("--lock", type=Path, required=True)
    p_chk.add_argument("--json", action="store_true")

    p_aud = sub.add_parser("audit", help="Audit .log and PDF metadata against 5-category VTO checks")
    p_aud.add_argument("main_tex", type=Path)
    p_aud.add_argument("--pdf", type=Path, default=None)
    p_aud.add_argument("--log", type=Path, default=None)
    p_aud.add_argument("--max-pages", type=int, default=None)
    p_aud.add_argument("--json", action="store_true")

    p_mar = sub.add_parser("margin-check", help="Pixel-scan rendered PDF pages for margin ink infringement")
    p_mar.add_argument("pdf", type=Path)
    p_mar.add_argument("--preset", choices=sorted(MARGIN_PRESETS), default="ieee-icme")
    p_mar.add_argument("--top", type=float, default=None, help="Min top margin in inches (overrides preset)")
    p_mar.add_argument("--bottom", type=float, default=None, help="Min bottom margin in inches (overrides preset)")
    p_mar.add_argument("--left", type=float, default=None, help="Min left margin in inches (overrides preset)")
    p_mar.add_argument("--right", type=float, default=None, help="Min right margin in inches (overrides preset)")
    p_mar.add_argument("--dpi", type=int, default=150)
    p_mar.add_argument("--ink-threshold", type=int, default=245, help="Grayscale threshold <255 treated as ink")
    p_mar.add_argument("--ignore-header-in", type=float, default=0.0)
    p_mar.add_argument("--ignore-footer-in", type=float, default=0.0)
    p_mar.add_argument(
        "--review-mode",
        action="store_true",
        help="Ignore outer 0.58 in side gutters reserved for anonymous conference review line numbers",
    )
    p_mar.add_argument("--review-gutter-in", type=float, default=0.0, help="Custom outer left/right gutter to ignore (in)")
    p_mar.add_argument("--json", action="store_true")

    p_bbl = sub.add_parser("bbl-diff", help="Verify byte-exact & citation-order equality between two .bbl files")
    p_bbl.add_argument("bbl_a", type=Path)
    p_bbl.add_argument("bbl_b", type=Path)
    p_bbl.add_argument("--json", action="store_true")

    p_snap = sub.add_parser("snapshot", help="Create a lightweight rollback snapshot of LaTeX sources")
    p_snap.add_argument("tex_dir", type=Path)
    p_snap.add_argument("--tag", type=str, default=None)

    p_rb = sub.add_parser("rollback", help="Restore LaTeX sources from a prior snapshot")
    p_rb.add_argument("tex_dir", type=Path)
    p_rb.add_argument("--tag", type=str, default=None)

    p_ren = sub.add_parser("render", help="Render PDF pages to PNGs (+ optional contact sheet)")
    p_ren.add_argument("pdf", type=Path)
    p_ren.add_argument("--out-dir", type=Path, default=Path(".vto_pages"))
    p_ren.add_argument("--dpi", type=int, default=150)
    p_ren.add_argument("--sheet", action="store_true")

    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.cmd == "lock":
            fp = extract_integrity_fingerprint(args.main_tex)
            args.out.write_text(json.dumps(fp, indent=2, ensure_ascii=False), encoding="utf-8")
            print(
                f"LOCKED {args.main_tex.name} -> {args.out} "
                f"(cites={sum(fp['citations'].values())}, labels={len(fp['labels'])}, "
                f"numbers={sum(fp['numbers'].values())}, math={sum(fp['math_blocks'].values())}, "
                f"headings={len(fp['headings'])})"
            )
            return 0

        if args.cmd == "check-integrity":
            lock_data = json.loads(args.lock.read_text(encoding="utf-8"))
            res = check_integrity(args.main_tex, lock_data)
            if args.json:
                print(json.dumps(res, indent=2, ensure_ascii=False))
            else:
                status = "PASS" if res["passed"] else "FAIL"
                print(f"[{status}] Content integrity check ({res['violation_count']} violation group(s))")
                for v in res["violations"]:
                    print(f"  - {v['field']}: {json.dumps(v, ensure_ascii=False)[:240]}")
            return 0 if res["passed"] else 1

        if args.cmd == "audit":
            res = audit_latex(args.main_tex, pdf_path=args.pdf, log_path=args.log, max_pages=args.max_pages)
            if args.json:
                print(json.dumps(res, indent=2, ensure_ascii=False))
            else:
                status = "PASS" if res["passed"] else "WARN"
                print(f"[{status}] VTO Audit for {args.main_tex.name} (pages={res['pdf']['pages']})")
                for issue in res["issues"]:
                    print(f"  ! {issue}")
                if not res["issues"]:
                    print("  Deterministic log/PDF checks clean. Proceed to 5-category visual page review.")
            return 0 if res["passed"] else 1

        if args.cmd == "margin-check":
            base = dict(MARGIN_PRESETS[args.preset])
            min_top = args.top if args.top is not None else base["top"]
            min_bottom = args.bottom if args.bottom is not None else base["bottom"]
            min_left = args.left if args.left is not None else base["left"]
            min_right = args.right if args.right is not None else base["right"]
            gutter = args.review_gutter_in if args.review_gutter_in > 0 else (0.58 if args.review_mode else 0.0)
            res = check_pdf_margins(
                args.pdf,
                min_top=min_top,
                min_bottom=min_bottom,
                min_left=min_left,
                min_right=min_right,
                dpi=args.dpi,
                ink_threshold=args.ink_threshold,
                ignore_header_in=args.ignore_header_in,
                ignore_footer_in=args.ignore_footer_in,
                ignore_left_in=gutter,
                ignore_right_in=gutter,
            )
            if args.json:
                print(json.dumps(res, indent=2, ensure_ascii=False))
            else:
                status = "PASS" if res["passed"] else "FAIL"
                print(
                    f"[{status}] Margin check ({args.preset} @ {args.dpi} dpi) for {args.pdf.name}: "
                    f"{res['page_count']} page(s), {res['violation_count']} violation(s)"
                )
                for pinfo in res["pages"]:
                    if pinfo["blank"]:
                        print(f"  Page {pinfo['page']}: BLANK")
                    else:
                        flag = "OK" if not pinfo["violations"] else "VIOLATION"
                        print(
                            f"  Page {pinfo['page']} [{flag}]: top={pinfo['top_in']:.3f}\" "
                            f"bottom={pinfo['bottom_in']:.3f}\" left={pinfo['left_in']:.3f}\" right={pinfo['right_in']:.3f}\""
                        )
                for v in res["violations"]:
                    print(
                        f"  ! Page {v['page']} {v['side']}: {v['actual_in']:.3f}\" < {v['min_in']:.3f}\" "
                        f"(shortfall {v['shortfall_in']:.3f}\")"
                    )
            return 0 if res["passed"] else 1

        if args.cmd == "bbl-diff":
            res = diff_bbl_files(args.bbl_a, args.bbl_b)
            if args.json:
                print(json.dumps(res, indent=2, ensure_ascii=False))
            else:
                if res["byte_exact"]:
                    print(f"[PASS] BYTE-EXACT MATCH ({res['bibitem_count_a']} bibitems, sha256={res['sha256_a'][:12]})")
                else:
                    order = "ORDER_MATCH" if res["order_exact"] else "ORDER_DRIFT"
                    print(
                        f"[FAIL] BBL MISMATCH ({order}, counts={res['bibitem_count_a']} vs {res['bibitem_count_b']})"
                    )
                    if res["only_in_a"]:
                        print(f"  Only in {args.bbl_a.name}: {', '.join(res['only_in_a'][:10])}")
                    if res["only_in_b"]:
                        print(f"  Only in {args.bbl_b.name}: {', '.join(res['only_in_b'][:10])}")
                    if res["first_diff_line"]:
                        d = res["first_diff_line"]
                        print(f"  First diff at L{d['line']}: A='{d['a']}' | B='{d['b']}'")
            return 0 if res["byte_exact"] else 1

        if args.cmd == "snapshot":
            res = create_snapshot(args.tex_dir, tag=args.tag)
            print(f"SNAPSHOT {res['tag']} saved ({res['file_count']} files)")
            return 0

        if args.cmd == "rollback":
            res = rollback_snapshot(args.tex_dir, tag=args.tag)
            print(f"ROLLBACK to {res['tag']} complete ({res['restored_count']} files restored)")
            return 0

        if args.cmd == "render":
            res = render_pdf_pages(args.pdf, out_dir=args.out_dir, dpi=args.dpi, build_sheet=args.sheet)
            print(json.dumps(res, indent=2, ensure_ascii=False))
            return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
