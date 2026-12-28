// When the app was last used. On a phone it is kept in memory; in a browser all its tabs share it (lastTouch.web.ts).
let last = Date.now();
export const touched = (at = Date.now()) => { last = at; };
export const lastTouch = () => last;
export const sayLeft = () => undefined;
export const onOtherTab = (_fn: () => void) => () => undefined;
