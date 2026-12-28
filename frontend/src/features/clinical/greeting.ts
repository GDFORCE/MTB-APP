/** The name Home greets with: "Dr. Kiran" for PIs and CRCs, the first name for everyone else ("" when there is none). */
export function greetName(fullName: string | undefined, role?: string): string {
  const words = (fullName || "").trim().split(/\s+/);
  while (words.length > 1 && /^(dr|prof|mr|mrs|ms|mx)\.?$/i.test(words[0])) words.shift();
  const first = words[0] || "";
  return first && (role === "pi" || role === "crc") ? `Dr. ${first}` : first;
}
