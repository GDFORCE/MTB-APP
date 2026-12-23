// The sign-in made by finishing registration, handed from "Set your password" to
// "Registration Successful". Kept in memory, never in the route: on the web route
// parameters are shown in the address bar and stay in the browser history.
export type NewSession = { access_token: string; refresh_token: string; user: any };

let held: NewSession | null = null;

export function holdNewSession(session: NewSession | null) {
  held = session;
}

export function newSession(): NewSession | null {
  return held;
}
