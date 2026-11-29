"""Protocol PDF -> schema v3 schedule definition.

Step 1 ``parse.build``: one record per physical PDF page. The PDF's own text is kept exactly; LlamaParse
(agentic tier) adds table layout, text inside pictures and text of scanned pages, each labelled as its
reading. The markdown (``<!-- Page N -->`` markers) is built from those records, and ``check_delivery``
confirms every page arrived in full.
Step 2 ``pipeline.Pipeline``: four checked model calls fill kit-protocol-schedule-v3.schema.json.

Run it with ``python -m app.protocol_v3 <protocol.pdf | protocol.md> --out <folder>`` from ``backend/``.
"""

from .parse import pdf_to_markdown, split_pages
from .pipeline import Pipeline, ReplayClient

__all__ = ["Pipeline", "ReplayClient", "pdf_to_markdown", "split_pages"]
