// Who sees a file of a trial, in words (owner, 2026-12-28). The server decides (backend/trial_files.py).
export type Reader = { sponsorLike: boolean; /** The reader's organization is an SMO. */ smo: boolean; hasSponsor: boolean };

export function audienceLabel(file: { audience?: string; from_org?: string }, reader: Reader): string {
  if (file.audience === "everyone") return "For every hospital";
  if (file.audience === "hospital") return file.from_org ? `From ${file.from_org}` : "From a hospital";
  if (file.audience !== "own") return "";
  return `Only your ${reader.smo ? "organization" : "hospital"}${reader.hasSponsor ? " and the sponsor" : ""}`;
}

/** The line under Upload Document. */
export function uploadHint(reader: Reader): string {
  if (reader.sponsorLike) return "What you upload here is seen by every hospital in this trial.";
  const own = `your ${reader.smo ? "organization" : "hospital"}`;
  return `What you upload here is seen by ${reader.hasSponsor ? `${own} and the sponsor` : `${own} only`}. Do not upload files with patient names.`;
}
