// The words of a chat with somebody who no longer looks after the patient (backend: _chat_closed_for).
export type ClosedFor = { name: string; left: boolean; next: { id: string; name: string; role: string } | null; phone: string };

export function closedWords(c: ClosedFor) {
  const who = c.name || "This person";
  const title = c.left ? `${who} no longer works here.` : `${who} no longer looks after you.`;
  if (!c.next) return { title, text: "Your study team will write to you here.", button: "" };
  const name = c.next.name || (c.next.role === "pi" ? "Your study doctor" : "Your coordinator");
  return { title, text: `${name} is your ${c.next.role === "pi" ? "study doctor" : "coordinator"} now.`, button: `Write to ${name}` };
}
