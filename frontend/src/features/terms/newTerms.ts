// The words of the "new terms" pop-up. No React here, so it is tested on its own.
export type NewTerms = { id: string; type: "ToS" | "Privacy"; version: string; what_is_new: string; content: string };

export function termsWords(t: Pick<NewTerms, "type" | "version" | "what_is_new">): { title: string; about: string; tick: string } {
  const terms = t.type === "ToS";
  const summary = t.what_is_new.trim();
  return {
    title: terms ? "Our terms have changed" : "Our privacy policy has changed",
    about: `${terms ? "Terms of Service" : "Privacy Policy"}, version ${t.version}${summary ? `\nWhat is new: ${summary}${/[.!?]$/.test(summary) ? "" : "."}` : ""}`,
    tick: `I have read and accept the new ${terms ? "terms" : "privacy policy"}`,
  };
}
