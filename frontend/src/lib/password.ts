/** The five rules the server checks (`_require_strong_password`). An emoji is one character there and two in JavaScript. */
export const PASSWORD_RULES: { label: string; test: (p: string) => boolean }[] = [
  { label: "8+ characters", test: (p) => Array.from(p).length >= 8 },
  { label: "Uppercase letter", test: (p) => /[A-Z]/.test(p) },
  { label: "Lowercase letter", test: (p) => /[a-z]/.test(p) },
  { label: "Number", test: (p) => /[0-9]/.test(p) },
  { label: "Special character", test: (p) => /[^A-Za-z0-9]/.test(p) },
];
