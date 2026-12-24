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
import { colors } from "@/src/theme/tokens";
import { memberGroups, plural, roleOne, sitesOf } from "./model";
import type { Ask } from "./OrgConsole";

export function SitesTab({ orgId, orgName, sites, members, trials, ask, say, reload }: {
  orgId: string; orgName: string; sites: OrgSite[]; members: OrgMember[]; trials: OrgTrial[];
  ask: (q: Ask) => void; say: (words: string) => void; reload: () => Promise<void>;
}) {
  const router = useRouter();
  const [open, setOpen] = useState<OrgSite | null>(null);
  const [adding, setAdding] = useState(false);
  const working = memberGroups(members).working;
  const peopleAt = (site: OrgSite) => working.filter((m) => sitesOf(m).includes(site.name));
  const trialsAt = (site: OrgSite) => trials.filter((t) => t.sites?.includes(site.name));

  const remove = (site: OrgSite) => {
    const n = peopleAt(site).length;
    setOpen(null);
    ask({
      icon: Building2, tone: colors.destructive, title: `Remove ${site.name}?`, testID: "remove-hospital",
      message: n ? `${plural(n, "person works", "people work")} there. They stay members, but the hospital leaves your network.` : `It will no longer be in the network of ${orgName}.`,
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
                <View style={{ flex: 1, minWidth: 0 }}><Body weight="600">{t.title || t.protocol_id || "Trial"}</Body><Small style={{ marginTop: 2 }}>{[t.protocol_id, plural(t.enrolled || 0, "patient")].filter(Boolean).join(" · ")}</Small></View>
                <ChevronRight size={18} color={colors.mutedFg} />
              </Pressable>
            ))}
          </ListGroup>
          <ListGroup title="People here" note={peopleAt(open).length ? undefined : "Nobody works at this hospital yet."}>
            {peopleAt(open).map((m) => <View key={m.id} style={s.person}><Body weight="600">{m.name || m.email}</Body><Small style={{ marginTop: 2 }}>{[roleOne(m.role), m.designation].filter(Boolean).join(" · ")}</Small></View>)}
          </ListGroup>
          <View style={{ alignItems: "center" }}><TextAction testID="remove-site" label="Remove this hospital" destructive onPress={() => remove(open)} /></View>
        </View> : null}
      </Sheet>
      {adding ? <AddHospital orgId={orgId} onClose={() => setAdding(false)} onDone={async (name) => { setAdding(false); say(`${name} is in your network.`); await reload(); }} /> : null}
    </View>
  );
}

function AddHospital({ orgId, onClose, onDone }: { orgId: string; onClose: () => void; onDone: (name: string) => Promise<void> }) {
  const [name, setName] = useState("");
  const [address, setAddress] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const save = async () => {
    setBusy(true); setError("");
    try { await api.post(`/org/${orgId}/sites`, { name: name.trim(), address: address.trim() }); await onDone(name.trim()); }
    catch (e) { setError(errorText(e, "Couldn't add the hospital.")); setBusy(false); }
  };
  return (
    <Sheet open onClose={onClose} title="Add a hospital">
      <View style={{ gap: 14 }}>
        <Field label="Hospital name" required><KitInput testID="site-name" value={name} onChangeText={(v) => { setName(sanitizeOrgName(v)); setError(""); }} placeholder="e.g. Apollo Hospitals" /></Field>
        <Field label="Address"><KitInput value={address} onChangeText={(v) => setAddress(sanitizeAddress(v))} multiline placeholder="Street, city, PIN" /></Field>
        {error ? <Small color={colors.destructive}>{error}</Small> : null}
        <PrimaryButton label="Add hospital" disabled={!name.trim()} loading={busy} onPress={save} gradient={false} />
      </View>
    </Sheet>
  );
}

const s = StyleSheet.create({
  row: { flexDirection: "row", alignItems: "center", gap: 8, paddingVertical: 12 },
  person: { paddingVertical: 12 },
});
