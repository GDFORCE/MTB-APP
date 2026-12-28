// Two hospitals of one SMO with the same name: the place tells them apart. The same rules as backend/hospital_names.py
// (change both or neither; both read the examples in backend/tests/fixtures/hospital_names.json).
export type NamedHospital = { name: string; address: string; googlePlaceId?: string };

const WIDE = new Set(["india", "bharat", "andhra pradesh", "arunachal pradesh", "assam", "bihar", "chhattisgarh", "goa", "gujarat", "haryana",
  "himachal pradesh", "jharkhand", "karnataka", "kerala", "madhya pradesh", "maharashtra", "manipur", "meghalaya", "mizoram",
  "nagaland", "odisha", "orissa", "punjab", "rajasthan", "sikkim", "tamil nadu", "telangana", "tripura", "uttar pradesh",
  "uttarakhand", "west bengal"]);

const words = (text: string) => text.split(/\s+/).filter(Boolean).join(" ");
const key = (text?: string) => words((text || "").normalize("NFKC").replace(/\p{Cf}/gu, "")).replace(/^[ .,;:\-_]+|[ .,;:\-_]+$/g, "").toLowerCase();
/** The parts of an address between commas, without a PIN code. */
const parts = (address: string) => address.split(/[,;\n]+/)
  .map((p) => words(p.replace(/\b\d{3}\s?\d{3}\b/g, " ")).replace(/^[ .\-]+|[ .\-]+$/g, "")).filter((p) => key(p));

const samePlace = (a: NamedHospital, b: NamedHospital) => (!!a.googlePlaceId && a.googlePlaceId === b.googlePlaceId)
  || parts(a.address).map(key).sort().join("|") === parts(b.address).map(key).sort().join("|");

/** One hospital typed twice: the same name at the same place. */
export const enteredTwice = (rows: NamedHospital[]) => rows.some((a, i) => !!key(a.name) && !!key(a.address)
  && rows.some((b, j) => j > i && key(a.name) === key(b.name) && samePlace(a, b)));

function placeOf(row: NamedHospital, others: NamedHospital[]) {
  const known = new Set(others.flatMap((o) => parts(o.address).map(key)));
  const own = parts(row.address).filter((p) => !known.has(key(p)));
  if (!own.length) return parts(row.address).join(", ");
  const good = own.filter((p) => !/\d/.test(p) && !WIDE.has(key(p)) && p.length > 3);
  return (good.length ? good : own).reduce((a, b) => b.length < a.length ? b : a);
}

/** The name the app will use for each hospital: with the place behind it when another one has the same name. */
export function shownNames(rows: NamedHospital[]): string[] {
  const out = rows.map((row, i) => {
    const twins = key(row.name) ? rows.filter((r, j) => j !== i && key(r.name) === key(row.name) && !samePlace(r, row)) : [];
    const place = twins.length ? placeOf(row, twins) : "";
    return place ? `${words(row.name)}, ${place}` : words(row.name);
  });
  return out.map((name, i) => out.filter((n) => key(n) === key(name)).length > 1 && parts(rows[i].address).length
    ? `${words(rows[i].name)}, ${parts(rows[i].address).join(", ")}` : name);
}
