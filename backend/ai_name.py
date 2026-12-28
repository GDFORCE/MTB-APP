"""The AI that reads protocols, by the name its maker gives it: from the server's settings, never typed by hand."""
import ast
import os
from pathlib import Path

MAKERS = {"openai": "OpenAI", "anthropic": "Anthropic"}


def _defaults() -> dict:
    """The models used when the settings name none. ``brief_engine/llm.py`` runs in a process of its own, so it is read, not imported."""
    tree = ast.parse((Path(__file__).parent / "brief_engine" / "llm.py").read_text(encoding="utf-8"))
    return next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "_DEFAULTS")


def reads_protocols() -> dict:
    maker = (os.getenv("BRIEF_LLM_PROVIDER") or "openai").strip().lower()
    strong, cheap = _defaults().get(maker, ("", ""))
    models = [os.getenv("MODEL_STRONG") or strong, os.getenv("MODEL_CHEAP") or cheap]
    return {"maker": MAKERS.get(maker, maker), "models": [m for m in dict.fromkeys(models) if m]}
