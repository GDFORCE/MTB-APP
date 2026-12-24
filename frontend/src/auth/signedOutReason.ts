// Why the server ended the session, shown once on the "signed out" page.
let reason = "";
let ended = false;
export const setSignedOutReason = (text: string) => { reason = text; ended = true; };
export const signedOutReason = () => reason;

/** The server ended the session and the "signed out" page has not been shown yet: the first screen must not replace it. */
export const sessionJustEnded = () => ended;
export const signedOutShown = () => { ended = false; };
