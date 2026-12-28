import { clockIn } from "./clocks.ts";

// The day the app works with. "Today" of visits is the day at the hospital that treats the patient, once that hospital has
// chosen its time zone (owner, 2026-12-28, no. 275); before that, the phone's own day. On a test system a tester can move it
// (no. 296). Only visits use it: the time of a message or of an audit row is always the real one.
let moved = "", hospital = "";
export const movedDay = () => moved;
/** "" goes back to the real day. */
export function moveDay(iso: string) { moved = /^\d{4}-\d{2}-\d{2}$/.test(iso) ? iso : ""; }
/** The one zone this person's visits are in; "" when there is none or there are several. */
export const hospitalZone = () => hospital;
export function setHospitalZone(zone: string) { hospital = zone || ""; }

export function today(): Date {
  const now = new Date();
  if (!moved) return clockIn(hospital, now);
  const [y, m, d] = moved.split("-").map(Number);
  return new Date(y, m - 1, d, now.getHours(), now.getMinutes(), now.getSeconds());
}
