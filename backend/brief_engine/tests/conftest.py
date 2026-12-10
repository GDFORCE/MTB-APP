"""The 2026-12-10 additions (run memory, coding tests) make extra model requests that older tests' fake clients do not
answer: they are off here unless a test turns them on (tests/test_memory_code_tests.py)."""
import pytest


@pytest.fixture(autouse=True)
def _older_tests_without_new_requests(monkeypatch, request):
    if "memory_code_tests" not in request.node.nodeid:
        monkeypatch.setenv("BRIEF_CODE_TESTS", "0")
        monkeypatch.setenv("BRIEF_MEMORY", "0")
