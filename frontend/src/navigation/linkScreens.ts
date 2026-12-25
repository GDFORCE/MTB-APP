// The screens an emailed or texted link opens (a new password, an invitation). They work without being signed in, so a session
// that has ended must not cover them with "Session expired": the person came for the link.
let onLink = false;
export const isLinkScreen = (segments: string[]) => segments[0] === "invite" || (segments[0] === "(auth)" && segments[1] === "reset-password");
export const setOnLinkScreen = (value: boolean) => { onLink = value; };
export const onLinkScreen = () => onLink;
