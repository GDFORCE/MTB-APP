// Browser only: the Back button must show the page it names.
//
// expo-router writes down, for every address in the browser's history, which screens were open. It does so before a group
// of screens such as (app)/clinical has reported its own page, so the note said only "clinical". Back then showed the right
// address with the wrong page in it (Organization Members instead of Profile, seen 2026-12-24). The navigator itself knows
// the whole answer, so the note is taken from there. Phones have no such history and never load this file.
import { store } from "expo-router/build/global-state/router-store";

const original = Object.getOwnPropertyDescriptor(store, "state")?.get;
if (original) {
  Object.defineProperty(store, "state", {
    configurable: true,
    enumerable: true,
    get: () => (store.navigationRef?.isReady?.() ? store.navigationRef.getRootState() : undefined) ?? original.call(store),
  });
}
