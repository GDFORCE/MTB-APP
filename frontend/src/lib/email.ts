// Marks that show nothing but come along when an email is copied from a page or a chat.
const HIDDEN = /[\u00AD\u200B-\u200F\u202A-\u202E\u2060\uFEFF]/g;
// Letters of any script, digits and the signs mail systems accept. A curly quote or an emoji is not one.
const NOT_ALLOWED = /[^\p{L}\p{M}\p{N}@.!#$%&'*+/=?^_`{|}~-]/u;

const NOT_ALLOWED_SAVED = /[,<>()[\]":;\\]/;

/** The email as it is saved and sent. */
export function cleanEmail(typed = ""): string {
  return typed.replace(HIDDEN, "").trim().toLowerCase();
}

/** What is wrong with a typed email, in words for the person typing it; "" when it is fine.
 *  The server checks the same at sign-up and when an email is changed (`_real_email`).
 *  `saved`: the person types the email of an account they already have. Older accounts may hold a
 *  sign that is refused for a new one, and must still get their code. */
export function emailProblem(typed: string, saved = false): string {
  const email = cleanEmail(typed);
  if (/\s/.test(email)) return "Email ID can't contain spaces.";
  const symbol = email.match(saved ? NOT_ALLOWED_SAVED : NOT_ALLOWED)?.[0];
  if (symbol) return `Email ID can't contain ${symbol}`;
  const [name, address = "", ...more] = email.split("@");
  if (more.length) return "Email ID can have only one @.";
  if (email.startsWith(".")) return "Email ID can't start with a dot.";
  if (email.includes("..")) return "Email ID can't have two dots together.";
  if (name.endsWith(".")) return "Email ID can't have a dot just before the @.";
  if (email.endsWith(".")) return "Email ID can't end with a dot.";
  const parts = address.split(".");
  if (email.length > 254 || name.length > 64 || parts.some((part) => part.length > 63)) return "Email ID is too long.";
  if (parts.length > 1 && /^\p{N}+$/u.test(parts[parts.length - 1])) return "Email ID can't end with numbers. It should end like .com or .in";
  // Each part after the @ is letters, digits and inner hyphens; the last has at least two characters.
  const good = (part: string) => /^[\p{L}\p{N}]([\p{L}\p{M}\p{N}-]*[\p{L}\p{M}\p{N}])?$/u.test(part);
  return name && parts.length > 1 && parts.every(good) && parts[parts.length - 1].length > 1 ? "" : "Enter a valid email address.";
}
