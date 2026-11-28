# Flow map example screens

Builds the private example page <https://claude.ai/artifact/58jdAUXDaJKz99i6ju2z8D> (no AI calls):

```text
cd backend
python -X utf8 ../docs/flow-map-ui-preview/make_data.py . <out>/data.json
cd ..
node --experimental-strip-types docs/flow-map-ui-preview/make_page.mts . <out>/data.json docs/flow-map-ui-preview/template.html <out>/flow-map-preview.html
```

- `make_data.py` runs the backend follower on the example map `backend/app/flowmap/examples/cycles_toxicity.map.json`
  for four synthetic patients, and adds the flowchart, the checker result and the required inputs.
- `make_page.mts` lays out each schedule with the app's own `frontend/src/features/flowmap/timeline.ts`, so the
  page shows the rows the app shows.
- `template.html` draws them in kit's Focus look (`frontend/src/features/kit/focus.ts`, `FlowScreen.tsx`,
  `PatientTimeline.tsx`).
