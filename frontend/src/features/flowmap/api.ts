// The flow map preview API (backend/flowmap_routes.py): stateless; off unless the server sets FLOWMAP_PREVIEW=1.
import { api } from "@/src/api/client";
import type { CheckResult, FlowMap, FlowRecord, FollowResult, Graph, SiteSettings } from "./types";

export async function listExampleMaps(): Promise<{ id: string; title: string }[]> {
  return (await api.get("/flowmap/examples")).data;
}

export async function getExampleMap(id: string): Promise<FlowMap> {
  return (await api.get(`/flowmap/examples/${encodeURIComponent(id)}`)).data;
}

export async function checkMap(map: FlowMap): Promise<CheckResult> {
  return (await api.post("/flowmap/check", { map })).data;
}

export async function mapGraph(map: FlowMap): Promise<Graph> {
  return (await api.post("/flowmap/graph", { map })).data;
}

export async function followRecord(map: FlowMap, record: FlowRecord, asOf: string, site?: SiteSettings,
                                   study?: { entries: FlowRecord["entries"] }): Promise<FollowResult> {
  return (await api.post("/flowmap/follow", { map, record, asOf, site: site ?? null, study: study ?? null })).data;
}
