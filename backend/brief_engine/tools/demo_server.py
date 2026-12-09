"""DEV/DEMO: run the UI without API keys. Parsing is replaced by copying a saved LlamaParse result,
the LLM by the test FakeLLM (answers built from the BP11-301 gold brief).

    python tools/demo_server.py path/to/01_parse.json [port]
"""
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "tests"))

import uvicorn  # noqa: E402

import server  # noqa: E402
from test_pipeline import FakeLLM  # noqa: E402

saved = Path(sys.argv[1])
server.parse_fn = lambda pdf, run: shutil.copy(saved, run / "01_parse.json")
server.make_llm = lambda run: FakeLLM()
uvicorn.run(server.app, port=int(sys.argv[2]) if len(sys.argv) > 2 else 8000)
