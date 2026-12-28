export type GoneChat = { title: string; message: string };

/** What to say when the server refused to open a chat; null when it is something else, such as no internet. */
export function goneChat(e: any): GoneChat | null {
  const status = e?.response?.status;
  const reason = e?.response?.data?.detail;
  // A private chat with a patient who has another doctor or coordinator now: the server says so.
  if (status === 403 && typeof reason === "string" && /closed for you/.test(reason)) return { title: "This chat is closed", message: reason };
  if (status === 403) return { title: "You are no longer in this group", message: "Someone removed you, or you left it. To come back, ask the person who runs the group to add you." };
  if (status === 404) return { title: "This chat no longer exists", message: "It was deleted. Your other chats are still in Messages." };
  return null;
}
