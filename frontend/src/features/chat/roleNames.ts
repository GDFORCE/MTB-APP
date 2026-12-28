type Who = { role?: string | null; org_admin?: boolean | null; organization?: string | null };
/** What a person is called in the chats. An administrator who is a PI is shown as PI: their role is PI. The other people
 * in the office of a hospital or an SMO are not administrators. */
const NAMES: Record<string, string> = {
  admin: "Administrator", site: "Administrator", smo: "Administrator", pi: "PI", crc: "Study Coordinator", sponsor: "Sponsor", cro: "CRO", patient: "Patient",
};
export const roleName = (person?: Who | null): string => {
  const role = (person?.role || "").toLowerCase();
  if ((role === "smo" || role === "site") && !person?.org_admin) return role === "smo" ? "SMO office" : "Hospital office";
  return NAMES[role] || "";
};
/** "Study Coordinator · Apollo Hospital" */
export const roleLine = (person?: Who | null): string =>
  [roleName(person), person?.organization].filter(Boolean).join(" · ");

export const NAME_MOST = 80, ABOUT_MOST = 280;
/** Beside the field, while typing; "" when it fits. */
export const tooLong = (what: "name" | "description", text: string): string => {
  const most = what === "name" ? NAME_MOST : ABOUT_MOST, n = text.trim().length;
  return n > most ? `The ${what} is too long: ${n} of ${most} letters.` : "";
};

export type LeftOut = { id: string; name: string; reason: string };
/** The question before a group is made with the people of another group, when some of them cannot be in it. */
export function leftOutQuestion(out: LeftOut[], left: number): { title: string; message: string } {
  const title = out.length === 1 ? `${out[0].name} cannot be added` : `${out.length} people cannot be added`;
  const why = out.length === 1 ? `This person ${out[0].reason}.` : out.map((p) => `${p.name} ${p.reason}.`).join("\n");
  return { title, message: left ? `${why}\n\nMake the group with the other ${left === 1 ? "person" : `${left} people`}?` : `${why}\n\nNobody is left, so no group is made.` };
}
