/** A name a phone can store: a slash or a # in a protocol's or a sender's file name broke the path. */
export function safeFileName(name: string): string {
  const clean = name.trim().replace(/[^A-Za-z0-9._-]+/g, "_").replace(/^\.+/, "");
  const dot = clean.lastIndexOf("."), ending = dot > 0 ? clean.slice(dot, dot + 10) : "";
  return `${(dot > 0 ? clean.slice(0, dot) : clean).slice(0, 80) || "file"}${ending}`;
}
