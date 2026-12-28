// The sentences of "About and security". A DRAFT until a lawyer has read them (owner, 2026-12-28, no. 297): change them here only.
// Left out until the owner has given the facts: where the data is stored, and how to report a security problem.
export const WHAT_FOR = "MyTrialBoard plans study visits and reminds people. It does not decide on treatment. Follow the protocol and the investigator.";
export const KEPT_SHORT = "Who can read it, and how it is protected.";
export const KEPT: { title: string; text: string }[] = [
  { title: "Who can read a patient's record", text: "Only the patient, and the patient's own investigator and coordinator, see the name and the answers. Colleagues at the same hospital see the patient number. The sponsor and the CRO see the number and the visit dates. MTB sees a name only during emergency access, which is written down." },
  { title: "Hospitals are kept apart", text: "A hospital never sees the patients or staff of another hospital, also when both work on the same trial." },
  { title: "On the way and on your phone", text: "Everything travels over a protected connection (TLS). What the phone keeps for the time without internet is stored in its secure storage and is deleted when you sign out." },
  { title: "What is written down", text: "Changes to records, files that are downloaded and sign-ins are written down with the name and the time. Nobody can change or delete these lines in the app." },
  { title: "The AI", text: "An AI reads study protocols and prepares the visit schedule. A person checks and approves it by name. Patient records are not given to it." },
];
