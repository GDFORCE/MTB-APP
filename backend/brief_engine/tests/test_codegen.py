import json, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BRIEF = {"time_convention": {"anchor_visit": "V2", "day_zero_exists": False},
         "visits": [{"id": "V1", "day_from": -28, "day_to": -1, "anchor": "V2"},
                    {"id": "V2", "day": 1, "anchor": "V2"}, {"id": "V3", "day": "15", "anchor": "V2"}]}
MD = "S1 [V2] WHEN x -> y\nS2 [V3] WHEN x -> y\n### 8. All patient paths\n1. **P1 — a:** x\n### 9. Inputs\n"
GOOD = '''from datetime import date, timedelta
def generate_schedule(inp, today=None): return {}   # S1 S2
PATH_EXAMPLES = {"P1": {}}
def nominal_dates(a): return {"V2": a, "V3": a + timedelta(days=14)}
'''


def run(tmp, code):
    (tmp / "b.md").write_text(MD); (tmp / "b.json").write_text(json.dumps(BRIEF)); (tmp / "s.py").write_text(code)
    return subprocess.run([sys.executable, str(ROOT / "codegen/check_coverage.py"),
                           str(tmp / "b.md"), str(tmp / "b.json"), str(tmp / "s.py")], capture_output=True, text=True)


def test_pass(tmp_path):
    r = run(tmp_path, GOOD)
    assert r.returncode == 0, r.stdout


def test_catches_day0_bug_and_missing_rule(tmp_path):
    r = run(tmp_path, GOOD.replace("# S1 S2", "# S1").replace("days=14", "days=15"))
    assert r.returncode == 1 and "missing: ['2']" in r.stdout and "V3" in r.stdout
