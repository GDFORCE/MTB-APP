// The page a link asked for while nobody was signed in, opened once right after signing in.
let wanted = "";
export function wantAfterSignIn(path: string) {
  if (/^\/conversations\/join\/[^/]+$/.test(path)) wanted = path;
}
export function takeAfterSignIn(): string {
  const path = wanted;
  wanted = "";
  return path;
}
