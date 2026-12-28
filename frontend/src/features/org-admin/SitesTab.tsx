// SMO admin, Hospitals: the hospitals in the network, who works at each and which trials run there.
import React, { useState } from "react";
import { Pressable, StyleSheet, View } from "react-native";
import { useRouter } from "expo-router";
import { Building2, ChevronRight } from "lucide-react-native";
import { api } from "@/src/api/client";
import { errorText } from "@/src/api/errorText";
import { Body, Button, Small } from "@/src/components/ui";
import { ListGroup, TextAction } from "@/src/components/list-parts";
import { EmptyCard, Field, KitInput, PrimaryButton, Sheet, type OrgMember, type OrgSite, type OrgTrial } from "@/src/components/org-admin-kit";
import { sanitizeAddress, sanitizeOrgName } from "@/src/lib/validators";
import { colors, fonts } from "@/src/theme/tokens";
import { memberGroups, patientsAt, plural, roleOne, sitesOf, unclearText } from "./model";
import type { Ask } from "./OrgConsole";
import { refused, say } from "@/src/lib/messages";

type Removal = { patients: number; waiting: number; people: string[]; only_here: string[] };

export function SitesTab({ orgId, orgName, sites, members, trials, ask, reload, onMembers }: {
  orgId: string; orgName: string; sites: OrgSite[]; members: OrgMember[]; trials: OrgTrial[];
  ask: (q: Ask) => void; reload: () => Promise<void>; onMembers: () => void;
}) {
  const router = useRouter();
  const [open, setOpen] = useState<OrgSite | null>(null);
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<OrgSite | null>(null);
  const [blocked, setBlocked] = useState<(Removal & { site: OrgSite }) | null>(null);
  const working = memberGroups(members).working;
  const peopleAt = (site: OrgSite) => working.filter((m) => sitesOf(m).includes(site.name));
  const trialsAt = (site: OrgSite) => trials.filter((t) => t.sites?.includes(site.name));

  // The server says what stands in the way: people of a hospital with patients cannot be left without one.
  const remove = async (site: OrgSite) => {
    let r: Removal;
    try { r = (await api.get<Removal>(`/org/${orgId}/sites/${site.id}/removal`)).data; }
    catch (e) { refused(errorText(e, "Couldn't check this hospital. Please try again.")); return; }
    setOpen(null);
    if (r.patients || r.waiting) { setBlocked({ site, ...r }); return; }
    const alone = r.only_here;
    ask({
      icon: Building2, tone: colors.destructive, title: `Remove ${site.name}?`, testID: "remove-hospital",
      message: alone.length ? `${alone.length === 1 ? `${alone[0]} works` : `${alone.slice(0, -1).join(", ")} and ${alone[alone.length - 1]} work`} only there and ${alone.length === 1 ? "needs" : "need"} another workplace. Choose it under Members, "Choose workplace". They stay members.` : `It will no longer be in the network of ${orgName}.`,
      yes: "Yes, remove it", no: "Keep this hospital", failed: "Couldn't remove the hospital.",
      run: async () => { await api.delete(`/org/${orgId}/sites/${site.id}`); say(`${site.name} removed.`); },
    });
  };

  return (
    <View>
      {sites.length ? (
        <ListGroup testID="sites" title="Hospitals in your network" side={plural(sites.length, "hospital")}>
          {sites.map((site) => {
            const people = peopleAt(site), pis = people.filter((m) => m.role === "pi").length;
            return (
              <Pressable key={site.id} testID={`site-${site.id}`} accessibilityRole="button" onPress={() => setOpen(site)} style={({ pressed }) => [s.row, pressed && { opacity: 0.7 }]}>
                <View style={{ flex: 1, minWidth: 0 }}>
                  <Body weight="600">{site.name}</Body>
                  {site.address ? <Small style={{ marginTop: 3 }}>{site.address}</Small> : null}
                  <Small style={{ marginTop: 3 }}>{[plural(people.length, "member"), plural(pis, "PI"), plural(trialsAt(site).length, "trial")].join(" · ")}</Small>
                </View>
                <ChevronRight size={18} color={colors.mutedFg} />
              </Pressable>
            );
          })}
        </ListGroup>
      ) : <EmptyCard icon={Building2} title="No hospitals yet" subtitle="Add the first hospital of your network." />}
      <Button testID="add-site" variant="secondary" style={{ marginTop: sites.length ? 0 : 16 }} onPress={() => setAdding(true)}>Add a hospital</Button>

      <Sheet open={!!open} onClose={() => setOpen(null)} title={open?.name || "Hospital"}>
        {open ? <View>
          {open.address ? <Small>{open.address}</Small> : null}
          <ListGroup title="Trials here" note={trialsAt(open).length ? undefined : "No trials at this hospital yet."}>
            {trialsAt(open).map((t) => (
              <Pressable key={t.id} accessibilityRole="button" onPress={() => { setOpen(null); router.push({ pathname: "/(app)/clinical/trial-summary", params: { id: t.id } }); }} style={s.row}>
                <View style={{ flex: 1, minWidth: 0 }}><Body weight="600">{t.title || t.protocol_id || "Trial"}</Body><Small style={{ marginTop: 2 }}>{[t.protocol_id, plural(patientsAt(t, open.name), "patient")].filter(Boolean).join(" · ")}</Small>{unclearText(t) ? <Small testID={`unclear-${t.id}`} color={colors.warning} style={{ marginTop: 2 }}>{unclearText(t)}</Small> : null}</View>
                <ChevronRight size={18} color={colors.mutedFg} />
              </Pressable>
            ))}
          </ListGroup>
          <ListGroup title="People here" note={peopleAt(open).length ? undefined : "Nobody works at this hospital yet."}>
            {peopleAt(open).map((m) => <View key={m.id} style={s.person}><Body weight="600">{m.name || m.email}</Body><Small style={{ marginTop: 2 }}>{[roleOne(m.role), m.designation].filter(Boolean).join(" · ")}</Small></View>)}
          </ListGroup>
          <Button testID="edit-site" variant="secondary" onPress={() => { setEditing(open); setOpen(null); }}>Edit name and address</Button>
          <View style={{ alignItems: "center", marginTop: 8 }}><TextAction testID="remove-site" label="Remove this hospital" destructive onPress={() => void remove(open)} /></View>
        </View> : null}
      </Sheet>
      <Sheet open={!!blocked} onClose={() => setBlocked(null)} title={`${blocked?.site.name} cannot be removed yet`}>
        {blocked ? <View testID="hospital-blocked">
          <Small style={{ lineHeight: 20 }}>
            <Small color={colors.foreground} style={{ fontFamily: fonts.semibold }}>{[blocked.patients ? `${plural(blocked.patients, "patient is", "patients are")} treated there` : "", blocked.waiting ? `${plural(blocked.waiting, "patient is", "patients are")} invited there` : ""].filter(Boolean).join(" and ")}</Small>
            {blocked.people.length ? ` and ${plural(blocked.people.length, "person works", "people work")} there: ${blocked.people.join(", ")}. Move the patients and change these workplaces first.` : ". Move the patients first."}
          </Small>
          <View style={{ marginTop: 18, gap: 8 }}>
            <PrimaryButton label="Open Members" gradient={false} onPress={() => { setBlocked(null); onMembers(); }} />
            <Button variant="secondary" onPress={() => setBlocked(null)}>Close</Button>
          </View>
        </View> : null}
      </Sheet>
      {adding ? <HospitalForm orgId={orgId} onClose={() => setAdding(false)} onDone={async (site) => { setAdding(false); say(`${site.name} is in your network.`); await reload(); }} /> : null}
      {editing ? <HospitalForm orgId={orgId} site={editing} onClose={() => setEditing(null)} onDone={async (site) => { setEditing(null); say(`${site.name} is saved.`); await reload(); }} /> : null}
    </View>
  );
}

/** A new hospital, or the name and address of one of the network corrected. */
function HospitalForm({ orgId, site, onClose, onDone }: { orgId: string; site?: OrgSite; onClose: () => void; onDone: (site: OrgSite) => Promise<void> }) {
  const [name, setName] = useState(site?.plain_name || site?.name || "");
  const [address, setAddress] = useState(site?.address || "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const save = async () => {
    setBusy(true); setError("");
    const typed = { name: name.trim(), address: address.trim() };
    try { await onDone((site ? await api.patch<OrgSite>(`/org/${orgId}/sites/${site.id}`, typed) : await api.post<OrgSite>(`/org/${orgId}/sites`, typed)).data); }
    catch (e) { setError(errorText(e, site ? "Couldn't save the hospital." : "Couldn't add the hospital.")); setBusy(false); }
  };
  return (
    <Sheet open onClose={onClose} title={site ? "Edit name and address" : "Add a hospital"}>
      <View style={{ gap: 14 }}>
        <Field label="Hospital name" required><KitInput testID="site-name" value={name} onChangeText={(v) => { setName(sanitizeOrgName(v)); setError(""); }} placeholder="e.g. Apollo Hospitals" /></Field>
        <Field label="Address"><KitInput testID="site-address" value={address} onChangeText={(v) => setAddress(sanitizeAddress(v))} multiline placeholder="Street, city, PIN" /></Field>
        {site ? <Small style={{ lineHeight: 19 }}>Everybody who works there and every patient stay with this hospital.</Small> : null}
        {error ? <Small color={colors.destructive}>{error}</Small> : null}
        <PrimaryButton label={site ? "Save" : "Add hospital"} disabled={!name.trim() || !!site && name.trim() === (site.plain_name || site.name) && address.trim() === (site.address || "")} loading={busy} onPress={save} gradient={false} />
      </View>
    </Sheet>
  );
}

const s = StyleSheet.create({
  row: { flexDirection: "row", alignItems: "center", gap: 8, paddingVertical: 12 },
  person: { paddingVertical: 12 },
});
