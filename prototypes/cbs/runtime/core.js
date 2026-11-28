// Evaluated inside QuickJS, never in the Node host. Only strings/numbers/JSON cross the boundary.
(() => {
  'use strict';
  const NativeDate = Date;
  const iso = (x) => x.toISOString().slice(0, 10);
  function day(s) {
    if (typeof s !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(s)) throw Error('ISO date required');
    const d = new NativeDate(s + 'T00:00:00Z');
    if (!Number.isFinite(+d) || iso(d) !== s) throw Error('Invalid date');
    return d;
  }
  function integer(n) { if (!Number.isSafeInteger(n)) throw Error('Integer required'); }
  const core = {
    days(s, n) { integer(n); const d = day(s); d.setUTCDate(d.getUTCDate() + n); return iso(d); },
    // Always relative to the original date: Jan 31 + 2 months = Mar 31, never Mar 28.
    months(s, n) {
      integer(n); const d = day(s), wanted = d.getUTCDate();
      d.setUTCDate(1); d.setUTCMonth(d.getUTCMonth() + n);
      const last = new NativeDate(+d); last.setUTCMonth(last.getUTCMonth() + 1); last.setUTCDate(0);
      d.setUTCDate(Math.min(wanted, last.getUTCDate())); return iso(d);
    },
    weekdayOnOrAfter(s, weekday) {
      integer(weekday); if (weekday < 0 || weekday > 6) throw Error('Invalid weekday');
      return core.days(s, (weekday - day(s).getUTCDay() + 7) % 7);
    },
    businessDays(s, n, calendar) {
      integer(n);
      if (!calendar || !calendar.id || !calendar.version || !Array.isArray(calendar.weekend) ||
          !Array.isArray(calendar.holidays) || new Set(calendar.weekend).size >= 7) throw Error('Explicit calendar required');
      if (Math.abs(n) > 10000) throw Error('Calendar horizon exceeded');
      let t = s, left = Math.abs(n), iterations = 0;
      while (left) {
        if (++iterations > 40000) throw Error('Calendar horizon exceeded');
        t = core.days(t, n < 0 ? -1 : 1);
        if (!calendar.weekend.includes(day(t).getUTCDay()) && !calendar.holidays.includes(t)) left--;
      }
      return t;
    },
    minutes(s, n) {
      if (!Number.isFinite(n) || typeof s !== 'string' || !/(Z|[+-]\d{2}:\d{2})$/.test(s)) throw Error('Explicit-offset timestamp required');
      const d = new NativeDate(s); if (!Number.isFinite(+d)) throw Error('Invalid timestamp');
      return new NativeDate(+d + n * 60000).toISOString();
    },
    earliest(values) {
      if (!values.length || values.some(x => x == null)) return null;
      const xs = values.slice().sort((a,b) => +new NativeDate(a) - +new NativeDate(b)); return xs[0];
    },
    latest(values) {
      if (!values.length || values.some(x => x == null)) return null;
      const xs = values.slice().sort((a,b) => +new NativeDate(a) - +new NativeDate(b)); return xs[xs.length-1];
    },
  };
  const freeze = (x) => { if (x && typeof x === 'object') { Object.values(x).forEach(freeze); Object.freeze(x); } return x; };
  const stringify = JSON.stringify.bind(JSON), parse = JSON.parse.bind(JSON);
  const run = (fn, json) => stringify(fn(freeze(parse(json)), core));
  Object.freeze(core);
  Object.defineProperty(globalThis, '__CBS_CORE__', {value: core});
  Object.defineProperty(globalThis, '__CBS_RUN__', {value: run});
  // Remove nondeterministic ambient sources and asynchronous jobs. No module loader or host callbacks.
  for (const name of ['Date', 'Promise', 'WeakRef', 'FinalizationRegistry', 'SharedArrayBuffer', 'Atomics', 'Intl', 'WebAssembly']) {
    Object.defineProperty(globalThis, name, {value: undefined, writable: false, configurable: false});
  }
  Object.defineProperty(Math, 'random', {value: () => { throw Error('Randomness is forbidden'); }, writable: false});
  // Protect trusted helpers against guest monkey-patching of intrinsic bindings/prototypes.
  for (const name of ['Object','Array','String','Number','Boolean','JSON','Math','Set','Map','Reflect']) {
    const intrinsic=globalThis[name];
    if(intrinsic?.prototype)Object.freeze(intrinsic.prototype);
    Object.freeze(intrinsic);
    Object.defineProperty(globalThis,name,{value:intrinsic,writable:false,configurable:false});
  }
})();
