import unittest

from research_agent_kit import fig_spec


class TestFigSpec(unittest.TestCase):
    def test_default_scaffold_passes_and_compiles_prompt(self) -> None:
        spec = fig_spec.scaffold_spec(figure_id="fig1", role="architecture", placed_width_mm=170.0)
        res = fig_spec.validate_spec(spec)
        self.assertTrue(res["passed"], res)
        self.assertGreaterEqual(res["metrics"]["effective_printed_pt"], 7.0)

        prompt = fig_spec.compile_handoff_prompt(spec, res)
        self.assertIn("# Figure Handoff Brief: fig1", prompt)
        self.assertIn("Gate 1 — Planner Monochrome Topology", prompt)
        self.assertIn("Gate 2 — Stylist Spec", prompt)

    def test_catches_tiny_printed_font_raw_latex_and_missing_boundary(self) -> None:
        spec = fig_spec.scaffold_spec(figure_id="fig_bad", role="architecture", placed_width_mm=85.0)
        # Oversized canvas shrinks 7.5pt down to ~2.5pt when placed in 85mm single column
        spec["canvas"]["canvas_width_in"] = 10.0
        spec["planner_topology"]["nodes"][0]["label"] = r"Input \alpha -> x_{t}"
        spec["planner_topology"]["boundary_cases"] = []

        res = fig_spec.validate_spec(spec)
        self.assertFalse(res["passed"])
        joined = "\n".join(res["errors"])
        self.assertIn("< 7.0 pt floor", joined)
        self.assertIn("leaks raw LaTeX/code token", joined)
        self.assertIn("boundary_cases is empty", joined)

    def test_deboxing_warning_and_empirical_carrier_guard(self) -> None:
        spec = fig_spec.scaffold_spec(figure_id="fig_boxes", role="architecture", placed_width_mm=170.0)
        for n in spec["planner_topology"]["nodes"]:
            n["primitive"] = "opaque_box"
        res = fig_spec.validate_spec(spec)
        self.assertTrue(any("De-boxing alert" in w for w in res["warnings"]))

        emp = fig_spec.scaffold_spec(figure_id="fig_bar", role="empirical", placed_width_mm=85.0)
        emp["carrier"] = "pptx-first"
        res_emp = fig_spec.validate_spec(emp)
        self.assertFalse(res_emp["passed"])
        self.assertTrue(any("code-from-csv" in e for e in res_emp["errors"]))


if __name__ == "__main__":
    unittest.main()
