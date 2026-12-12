"""The program writer gets the brief once (2026-12-11): brief.md without Part B (the YAML copy of brief.json)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import template_writer as w  # noqa: E402
from output import to_markdown  # noqa: E402


def test_part_b_left_out_and_everything_else_kept():
    md = ("# Protocol Brief — X\n\nTitle\n\nPart A is the narrative; Part B is the same content as YAML for the coder."
          "\n\n---\n\n## Reviewer decisions (already applied in Part A and Part B)\n\n| C1 | q | **a** |\n\n---\n\n"
          "## Part A — Narrative\n\nS1 [V1] WHEN x -> y\n\n---\n\n## Part B — YAML\n\n```yaml\nvisits: [{id: V1}]\n```\n")
    out = w.writer_brief_md(md)
    assert "```yaml" not in out and "visits: [{id: V1}]" not in out and "Part B" not in out
    assert "S1 [V1] WHEN x -> y" in out and "| C1 | q | **a** |" in out and "BRIEF INDEX (brief.json)" in out


def test_real_brief_md_shape_is_recognised():
    """to_markdown's own layout: if it changes, this fails instead of Part B silently staying in."""
    from types import SimpleNamespace
    import output
    b = SimpleNamespace(protocol=SimpleNamespace(id="X", sponsor=None, version=None, title="T"), conflicts=[])
    orig = output.to_yaml
    output.to_yaml = lambda brief: "visits: []\n"
    try:
        md = to_markdown(b, "S1 [V1] WHEN x -> y")
    finally:
        output.to_yaml = orig
    out = w.writer_brief_md(md)
    assert "```yaml" not in out and "S1 [V1] WHEN x -> y" in out


def test_no_part_b_unchanged():
    assert w.writer_brief_md("# B\n\nS1 [V1] x\n") == "# B\n\nS1 [V1] x\n"
