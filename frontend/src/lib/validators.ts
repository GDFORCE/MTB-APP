// Shared "sanitize as you type" helpers for free-text form fields.
// Each function strips characters that don't belong in that field type,
// so invalid input (e.g. digits in a person's name) can never be typed
// in the first place rather than being caught only at submit time.

// Latin-1 Supplement + Latin Extended-A covers accented Western names
// (é, ñ, ü, etc.) without pulling in full Unicode property escapes,
// which older Hermes builds may not support.
const LATIN_EXTENDED = "À-ſ";
// Hindi, Bengali, Punjabi, Gujarati, Odia, Tamil, Telugu, Kannada, Malayalam (one block after
// another), Urdu, and the invisible joiners these scripts are written with.
const INDIAN_SCRIPTS = "\\u0900-\\u0DFF\\u0600-\\u06FF\\u200C\\u200D";
const LETTERS = `a-zA-Z${LATIN_EXTENDED}${INDIAN_SCRIPTS}`;

const NAME_DISALLOWED = new RegExp(`[^${LETTERS}\\s'.-]`, "g");
const DESIGNATION_DISALLOWED = new RegExp(`[^${LETTERS}\\s'.,/&()-]`, "g");
const ORG_NAME_DISALLOWED = new RegExp(`[^${LETTERS}0-9\\s'.,&()-]`, "g");
const ADDRESS_DISALLOWED = new RegExp(`[^${LETTERS}0-9\\s'.,/#&-]`, "g");

/** Person names: letters, spaces, hyphens, apostrophes, periods (initials). No digits. */
export function sanitizeName(value: string): string {
  return value.normalize("NFC").replace(NAME_DISALLOWED, "");
}

/** The most a name or a designation may hold; the server has the same limit. */
export const NAME_MAX = 120;
/** One letter is not a name. An empty field says nothing: a form that needs the name says so itself. */
export const nameProblem = (value: string) => (value.trim().length === 1 ? "Write the full name." : "");

/** Job titles / roles: letters plus separators used in real designations (MD/PhD, Sr. Nurse). No digits. */
export function sanitizeDesignation(value: string): string {
  return value.normalize("NFC").replace(DESIGNATION_DISALLOWED, "");
}

/** Organization / site / hospital names: letters, digits, and common punctuation (e.g. "3M", "St. Mary's"). */
export function sanitizeOrgName(value: string): string {
  return value.normalize("NFC").replace(ORG_NAME_DISALLOWED, "");
}

/** Street addresses / city / state: letters, digits, and address punctuation (#, /, ,). */
export function sanitizeAddress(value: string): string {
  return value.normalize("NFC").replace(ADDRESS_DISALLOWED, "");
}

/** Digits only, optionally capped to a max length (phone numbers, OTP codes, numeric counts). */
/** The 10 digits of an Indian mobile number, whether typed or pasted with +91 or without. */
export function indianMobileDigits(value: string): string {
  const digits = value.replace(/\D/g, "").replace(/^0+/, "");
  return (digits.length > 10 && digits.startsWith("91") ? digits.slice(2) : digits).slice(0, 10);
}

export function sanitizeDigits(value: string, maxLength?: number): string {
  const digits = value.replace(/\D/g, "");
  return typeof maxLength === "number" ? digits.slice(0, maxLength) : digits;
}
