// Builds the preview page from the follower's real output (data.json, from make_data.py) and the app's own
// timeline code (frontend/src/features/flowmap/timeline.ts), so every row on the page is the row the app would show.
// Usage: node --experimental-strip-types make_page.mts <repo> <data.json> <template.html> <out.html>
import { readFileSync, writeFileSync } from "node:fs";
import { pathToFileURL } from "node:url";

const [repo, dataPath, templatePath, outPath] = process.argv.slice(2);
const T = await import(pathToFileURL(`${repo}/frontend/src/features/flowmap/timeline.ts`).href);
const D = JSON.parse(readFileSync(dataPath, "utf8"));
const names = T.namesOf(D.graph);
const label = (id: string) => names.label[id] ?? id;

function detail(row: any) {
  const o = row.occurrence, h = row.hold;
  if (h) return {
    tags: row.tags, why: row.why, quote: row.quote,
    lines: [["Paused from", h.from && T.short(h.from)], ["Resumed", h.resumed && T.short(h.resumed)],
            [h.outcome === "exceeded" ? "Stopped, not resumed by" : "Latest resume date", h.deadline && T.short(h.deadline)]].filter((l) => l[1]),
  };
  return {
    tags: row.tags, step: o.step, projected: !!(o.projected && !o.actual),
    lines: [["Planned", o.target ? T.short(o.target) : "No date yet"], ["Done", o.actual && T.short(o.actual)],
            ["Window", T.windowLine(o)], ["Not before", o.notBefore && T.short(o.notBefore)], ["Dose", o.dose],
            ["Booked", o.booked && T.short(o.booked)]].filter((l) => l[1]),
    waits: (o.needs ?? []).map((n: string) => T.plain(n, names)),
    because: (o.because ?? []).map((b: any) => ({ text: T.plain(b.effect, names).replace(/^./, (c: string) => c.toUpperCase()), page: b.page, quote: b.quote })),
    warnings: (o.warnings ?? []).map((w: string) => T.plain(w, names)), confirm: o.toConfirm ?? [],
  };
}

const recorded = (record: any) => [
  ...record.entries.map((e: any) => ({
    what: label(e.input),
    when: Object.entries(e.dates).map(([role, v]) => `${role} ${T.short(String(v))}`).join(", "),
    extra: Object.entries(e.fields).map(([k, v]) => `${k} ${v}`).join(", "),
  })),
  ...(record.steps ?? []).map((s: any) => {
    const [step, n] = s.key.split("#");
    const c = /^c(\d+)$/.exec(n ?? "");
    return { what: `${label(step)}${c ? `, cycle ${c[1]}` : ""}`, when: `${s.status} ${T.short(s.date)}`, extra: "" };
  }),
];

const first = D.patients[0].result.reviewerQuestions;
const page = {
  asOf: D.asOf, asOfText: T.short(D.asOf) + " " + D.asOf.slice(0, 4), site: D.site,
  protocol: { id: D.protocol.id, title: D.protocol.title.replace(/^Synthetic:\s*/i, "").replace(/\s*\(.*\)$/, "") },
  mermaid: D.mermaid, graph: D.graph, problems: D.problems, inputs: D.inputs.inputs,
  questions: D.questions.map((q: any) => {
    const r = first.find((x: any) => x.id === q.id);
    return { ...q, where: [...new Set((r?.where ?? []).map((w: string) => label(w.split(".")[1])))], affects: !!r?.affectsThisSchedule,
             aboutLabel: q.about ? label(q.about) : null };
  }),
  steps: D.graph.nodes.filter((n: any) => n.type === "step").map((n: any) => ({ id: n.id.slice(6), label: n.label })),
  patients: D.patients.map((p: any) => {
    const t = T.flowTimeline(p.result, D.graph);
    return {
      id: p.id, label: p.label, heading: t.heading, sub: t.sub, banners: t.banners, recorded: recorded(p.record),
      sections: t.sections.map((s: any) => ({ ...s, rows: s.rows.map(({ occurrence: _o, hold: _h, quote: _q, ...r }: any) => ({ ...r, detail: detail({ ...r, occurrence: _o, hold: _h, quote: _q }) })) })),
    };
  }),
};
const json = JSON.stringify(page).replace(/</g, "\\u003c");
writeFileSync(outPath, readFileSync(templatePath, "utf8").replace("/*DATA*/", json), "utf8");
console.log(`${outPath}: ${json.length} bytes of data`);
