"""Build an offline, escaped inspection report from completed corpus runs."""

import html
import json
from pathlib import Path

from source import MANIFEST, OUT


def render():
    reports = [
        json.loads((OUT / case["id"] / "report.json").read_text(encoding="utf-8"))
        for case in MANIFEST
    ]
    if any(
        not r["passed"] or r["api_calls"] or not r["release_blockers"] for r in reports
    ):
        raise ValueError(
            "Reports must pass, remain experimental and have zero provider calls"
        )
    esc = lambda v: html.escape(str(v))
    totals = {
        "protocols": len(reports),
        "checks": sum(r["checks"] for r in reports),
        "scenarios": sum(r["scenarios"] for r in reports),
        "questions": sum(len(r["questions"]) for r in reports),
        "rejections": sum(len(r["rejections"]) for r in reports),
        "api_calls": 0,
    }
    parts = [
        '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">',
        "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'\">",
        "<title>CBS — eleven protocol offline tests</title><style>body{font:16px system-ui;max-width:1200px;margin:auto;padding:24px;background:#f5f7fa;color:#172333}h1{font-size:28px}details,section{background:white;border:1px solid #d9dfe7;border-radius:10px;padding:18px;margin:16px 0}summary{font-weight:650;cursor:pointer}table{border-collapse:collapse;width:100%;font-size:14px}td,th{text-align:left;padding:9px;border-bottom:1px solid #e6eaf0;vertical-align:top}code{overflow-wrap:anywhere}.scroll{overflow:auto}.pending{color:#946000}.cancelled{color:#6a707a}pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:12px}.note{padding:14px;background:#fff4d9;border-radius:8px}a{color:#1656a7}li{margin:9px 0}</style>",
        '<h1>CBS protocol representation tests</h1><p class="note">Assistant-authored source review. Zero LLM API calls. These are focused representation/runtime checks, not automatic extraction accuracy, independent clinical review or complete protocol coverage. All artifacts remain blocked from release.</p>',
        "<p>"
        + " · ".join(esc(f'{k.replace("_", " ")}: {v}') for k, v in totals.items())
        + "</p>",
        "<p>Each program runs twice per scenario for deterministic output. Negative cases must be rejected. Preparations, instructions and tasks retain their own categories. Unreviewed source remains explicitly unreviewed.</p>",
        '<div class="scroll"><table><thead><tr><th>Protocol</th><th>Checks</th><th>Scenarios</th><th>Questions</th><th>Normal PDF upload</th></tr></thead><tbody>',
    ]
    questions = [
        "# Protocol questions from the offline CBS corpus",
        "",
        "Same assistant as program author; source-focused review only. No answers or clinical authority are implied.",
        "",
    ]
    for r in reports:
        parts.append(
            f'<tr><td><a href="#{esc(r["case"])}">{esc(r["case"])}</a></td><td>{r["checks"]}/{r["checks"]}</td><td>{r["scenarios"]}</td><td>{len(r["questions"])}</td><td>{esc(r["native_ingestion"]["status"])}</td></tr>'
        )
    parts.append("</tbody></table></div>")
    for r in reports:
        case = r["case"]
        schedule = json.loads(
            (OUT / case / "sample-schedule.json").read_text(encoding="utf-8")
        )
        questions += [f"## {case}", "", r["file"], ""]
        parts += [
            f'<details id="{esc(case)}"><summary>{esc(case)} — {r["checks"]} passed checks</summary>',
            f'<p>{esc(r["file"])}</p><p>{r["source_pages"]} source pages retained; {r["requirements"]} selected requirements; {r["unreviewed_units"]} units outside the tested subset.</p>',
            f'<p>SHA-256: <code>{esc(r["source_sha256"])}</code></p>',
            f'<p>Normal upload: {esc(r["native_ingestion"])}. This test used the explicit offline review path.</p>',
            "<h2>Source questions</h2><ol>",
        ]
        for q in r["questions"]:
            pages = ", ".join(map(str, sorted({c["page"] for c in q["citations"]})))
            parts.append(
                f'<li>{esc(q["text"])} <small>(PDF pages {esc(pages)})</small></li>'
            )
            questions.append(f'- **{q["id"]}**, PDF pages {pages}: {q["text"]}')
        if not r["questions"]:
            parts.append(
                "<li>No source question identified in this subset; this does not certify complete coverage.</li>"
            )
            questions.append(
                "No source question identified in this subset; incomplete coverage remains blocked."
            )
        questions.append("")
        parts += [
            "</ol><h2>Release blockers</h2><ul>",
            *[f"<li>{esc(x)}</li>" for x in r["release_blockers"]],
            "</ul><h2>Scope notes</h2><ul>",
            *[f"<li>{esc(x)}</li>" for x in r["notes"]],
            "</ul>",
            f'<p><a href="{esc(case)}/report.json">Detailed checks</a> · <a href="{esc(case)}/sample-schedule.json">Sample output JSON</a> · <a href="{esc(case)}/trace.mmd">Mermaid requirement/output trace</a></p>',
            '<h2>First synthetic scenario output</h2><p>Future dates are projections or explicitly labelled candidates. Pending items carry no assumed dates. This is a single scenario; use detailed checks for other branches.</p><div class="scroll"><table><thead><tr><th>Key / category</th><th>Item</th><th>Date / time / bounds</th><th>Status</th><th>Details</th></tr></thead><tbody>',
        ]
        for row in schedule["rows"]:
            when = row.get("date") or row.get("at") or ""
            bounds = (
                " to ".join(x or "…" for x in [row.get("earliest"), row.get("latest")])
                if row.get("earliest") or row.get("latest")
                else ""
            )
            parts.append(
                f'<tr class="{esc(row["status"])}"><td><code>{esc(row["key"])}</code><br>{esc(row["category"])}</td><td>{esc(row["label"])}</td><td>{esc(when)}<br>{esc(bounds)}</td><td>{esc(row["status"])}</td><td>{esc(json.dumps(row["details"],ensure_ascii=False))}</td></tr>'
            )
        parts.append("</tbody></table></div></details>")
    parts.append("</html>")
    (OUT / "report.html").write_text("\n".join(parts), encoding="utf-8")
    (OUT / "questions.md").write_text("\n".join(questions), encoding="utf-8")
    (OUT / "totals.json").write_text(json.dumps(totals, indent=2), encoding="utf-8")
    print(json.dumps(totals))


if __name__ == "__main__":
    render()
