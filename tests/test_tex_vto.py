import tempfile
import unittest
from pathlib import Path

from research_agent_kit import tex_vto

SAMPLE_TEX = r"""
\documentclass{article}
\begin{document}
\section{Introduction}
Our method achieves 91.4\% accuracy on Benchmark-A \cite{smith2025,lee2026}.
See Table~\ref{tab:main} and Eq.~\eqref{eq:loss}.

\begin{equation}\label{eq:loss}
\mathcal{L} = \mathcal{L}_{\text{ce}} + 0.5 \mathcal{L}_{\text{align}}
\end{equation}

\begin{table}[t]
\centering
\includegraphics[width=0.95\linewidth]{fig1.pdf}
\begin{tabular}{lc}
Baseline & 86.2 \\
Ours & 91.4 \\
\end{tabular}
\caption{Main results.}\label{tab:main}
\end{table}
\end{document}
"""


class TestTexVto(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.tex = self.root / "main.tex"
        self.tex.write_text(SAMPLE_TEX, encoding="utf-8")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_layout_only_tweaks_pass_integrity_lock(self) -> None:
        lock = tex_vto.extract_integrity_fingerprint(self.tex)
        # Pure layout adjustments (figure width, vspace, float specifier) must pass
        tweaked = SAMPLE_TEX.replace(r"\begin{table}[t]", r"\begin{table}[htbp]\vspace{-2pt}")
        tweaked = tweaked.replace(r"width=0.95\linewidth", r"width=0.88\linewidth")
        self.tex.write_text(tweaked, encoding="utf-8")

        report = tex_vto.check_integrity(self.tex, lock)
        self.assertTrue(report["passed"], report)

    def test_silent_number_or_citation_tampering_fails_lock(self) -> None:
        lock = tex_vto.extract_integrity_fingerprint(self.tex)
        tampered = SAMPLE_TEX.replace("91.4", "92.1", 1).replace(",lee2026", "")
        self.tex.write_text(tampered, encoding="utf-8")

        report = tex_vto.check_integrity(self.tex, lock)
        self.assertFalse(report["passed"])
        fields = {v["field"] for v in report["violations"]}
        self.assertIn("numbers", fields)
        self.assertIn("citations", fields)

    def test_log_audit_detects_overfull_and_undefined_refs(self) -> None:
        log = self.root / "main.log"
        log.write_text(
            "Overfull \\hbox (12.45pt too wide) in paragraph at lines 42--48\n"
            "Overfull \\hbox (1.80pt too wide) in paragraph at lines 60--61\n"
            "LaTeX Warning: Citation `missing2026' on page 3 undefined on input line 71.\n"
            "LaTeX Warning: Float too large for page by 14.2pt on input line 90.\n",
            encoding="utf-8",
        )
        res = tex_vto.audit_latex(self.tex, log_path=log)
        self.assertFalse(res["passed"])
        self.assertEqual(len(res["log"]["overfull_hbox_severe"]), 1)
        self.assertEqual(res["log"]["overfull_hbox_minor_count"], 1)
        self.assertEqual(res["log"]["undefined_citations"], ["missing2026"])
        self.assertEqual(len(res["vto_visual_checklist"]), 5)

    def test_snapshot_and_rollback(self) -> None:
        snap = tex_vto.create_snapshot(self.root, tag="pass1")
        self.assertEqual(snap["file_count"], 1)

        self.tex.write_text("CORRUPTED", encoding="utf-8")
        rb = tex_vto.rollback_snapshot(self.root, tag="pass1")
        self.assertEqual(rb["restored_count"], 1)
        self.assertEqual(self.tex.read_text(encoding="utf-8"), SAMPLE_TEX)

    def test_pgm_margin_measurement_pure_stdlib(self) -> None:
        # 100 dpi synthetic 8.5 x 11 inch page (850 x 1100), white background (255)
        w, h, dpi = 850, 1100, 100
        buf = bytearray([255] * (w * h))
        # Draw an ink block at x in [70..779] (left=0.70", right=0.70"), y in [80..1019] (top=0.80", bottom=0.80")
        for y in range(80, 1020):
            row = y * w
            buf[row + 70 : row + 780] = b"\x00" * 710
        pgm = f"P5\n# synthetic test\n{w} {h}\n255\n".encode("ascii") + bytes(buf)
        m = tex_vto.measure_pgm_margins(pgm, dpi=dpi)
        self.assertFalse(m["blank"])
        self.assertAlmostEqual(m["left_in"], 0.70, places=2)
        self.assertAlmostEqual(m["right_in"], 0.70, places=2)
        self.assertAlmostEqual(m["top_in"], 0.80, places=2)
        self.assertAlmostEqual(m["bottom_in"], 0.80, places=2)

        # Simulate anonymous review line numbers in outer 0.45" gutter; ignoring 0.58" must still measure 0.70" body
        for y in range(200, 900):
            row = y * w
            buf[row + 40 : row + 50] = b"\x00" * 10
            buf[row + 800 : row + 810] = b"\x00" * 10
        pgm_rev = f"P5\n{w} {h}\n255\n".encode("ascii") + bytes(buf)
        m_rev = tex_vto.measure_pgm_margins(pgm_rev, dpi=dpi, ignore_left_in=0.58, ignore_right_in=0.58)
        self.assertAlmostEqual(m_rev["left_in"], 0.70, places=2)
        self.assertAlmostEqual(m_rev["right_in"], 0.70, places=2)

    def test_bbl_diff_byte_exact_and_order_drift(self) -> None:
        a = self.root / "main.bbl"
        b = self.root / "main_cn.bbl"
        content = "\\begin{thebibliography}{2}\n\\bibitem{alpha} A.\n\\bibitem{beta} B.\n\\end{thebibliography}\n"
        a.write_text(content, encoding="utf-8")
        b.write_text(content, encoding="utf-8")
        r_ok = tex_vto.diff_bbl_files(a, b)
        self.assertTrue(r_ok["byte_exact"])
        self.assertTrue(r_ok["order_exact"])

        b.write_text(
            "\\begin{thebibliography}{2}\n\\bibitem{beta} B.\n\\bibitem{alpha} A.\n\\end{thebibliography}\n",
            encoding="utf-8",
        )
        r_bad = tex_vto.diff_bbl_files(a, b)
        self.assertFalse(r_bad["byte_exact"])
        self.assertFalse(r_bad["order_exact"])
        self.assertEqual(r_bad["first_diff_line"]["line"], 2)


if __name__ == "__main__":
    unittest.main()
