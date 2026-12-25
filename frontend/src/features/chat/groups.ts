/** Several patients in one group see each other's names and messages (owner, 24 December 2026: staff may do it, after
 * confirming). True when adding these people makes, or enlarges, such a group. */
export function patientsWillSeeEachOther(added: { role?: string }[], present: { role?: string }[] = []): boolean {
  const patients = (list: { role?: string }[]) => list.filter((person) => person.role === "patient").length;
  return patients(added) > 0 && patients(added) + patients(present) > 1;
}

export const PATIENTS_TOGETHER = {
  title: "Patients will see each other",
  message: "Everyone in this group sees all names and messages.\n\nUse it for general questions only, not for health details.",
};

export const patientCount = (n: number) => `${n} patient${n === 1 ? "" : "s"}`;

/** Who a message to a whole trial does not reach. */
export function notReached({ no_app = 0, left = 0 }: { no_app?: number; left?: number }): string {
  return [no_app ? `${patientCount(no_app)} ${no_app === 1 ? "has" : "have"} not joined the app yet` : "",
    left ? `${patientCount(left)} left the study` : ""].filter(Boolean).join(" and ");
}
