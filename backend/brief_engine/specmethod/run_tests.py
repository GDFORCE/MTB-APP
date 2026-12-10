"""Run a schedule.py on many test records in one isolated process (python -I run_tests.py <schedule.py> <tests.json>).
Prints {test id: result or {"error"}} as JSON. Uses template_runner's validation and restricted loading."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import template_runner  # noqa: E402


def main(code_path: str, tests_path: str) -> int:
    code = Path(code_path).read_text(encoding="utf-8")
    problems = template_runner.validate(code)
    tests = json.loads(Path(tests_path).read_text(encoding="utf-8"))
    if problems:
        print(json.dumps({"_refused": problems}))
        return 0
    module = template_runner.load(code)
    out = {}
    for t in tests:
        try:
            out[t["id"]] = template_runner._plain(module.generate_schedule(t["record"], t.get("today")))
        except Exception as error:  # noqa: BLE001 - reported per test
            out[t["id"]] = {"error": f"{type(error).__name__}: {error}"}
    disputes = getattr(module, "TEST_DISPUTES", None)
    if disputes is not None:
        out["_disputes"] = template_runner._plain(disputes)
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2]))
