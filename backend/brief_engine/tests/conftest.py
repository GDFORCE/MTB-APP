"""The 2026-12-10 additions (run memory, coding tests) make extra model requests that older tests' fake clients do not
answer: they are off here unless a test turns them on (tests/test_memory_code_tests.py)."""
import pytest


@pytest.fixture(autouse=True)
def _older_tests_without_new_requests(monkeypatch, request):
    if "single_test" not in request.node.nodeid:     # older tests were written for the staged checks
        monkeypatch.setenv("BRIEF_TEST", "staged")
    if "test_plan" not in request.node.nodeid:       # tests written for the 18-case batches (situations: test_test_plan.py)
        monkeypatch.setenv("BRIEF_TEST_PLAN", "cases")
    if "memory_code_tests" not in request.node.nodeid:
        monkeypatch.setenv("BRIEF_CODE_TESTS", "0")
        monkeypatch.setenv("BRIEF_MEMORY", "0")
    if "test_writer_model" not in request.node.nodeid:   # 2026-12-16: older tests expect one (strong) test writer
        monkeypatch.setenv("BRIEF_TEST_MODEL", "strong")
    if "case_check" not in request.node.nodeid:          # 2026-12-16: older fixture templates report no cases
        monkeypatch.setenv("BRIEF_CASE_CHECK", "0")
    # 2026-12-17: parallel became the default merge; older tests' fake clients answer the staged merge. Tests for
    # single/parallel set BRIEF_MERGE themselves (that overrides this), and the default test clears it.
    monkeypatch.setenv("BRIEF_MERGE", "staged")
    # 2026-12-19: the skeleton is two calls by default (core, then details); older fake clients answer one skeleton
    if "skeleton_split" not in request.node.nodeid:
        monkeypatch.setenv("BRIEF_SKELETON", "one")
    # 2026-12-22: the details are two calls side by side by default; older fake clients answer one details call
    if "speed_fixes" not in request.node.nodeid:
        monkeypatch.setenv("BRIEF_DETAILS", "one")
