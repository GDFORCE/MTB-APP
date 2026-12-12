const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

// ---------- header: mobile menu + scrolled state ----------
const header = document.querySelector('.header');
const menuButton = document.querySelector('.menu-toggle');
const navigation = document.querySelector('#navigation');
const mobile = window.matchMedia('(max-width: 960px)');

function setMenu(open = false) {
  menuButton.hidden = !mobile.matches;
  menuButton.setAttribute('aria-expanded', String(open));
  menuButton.textContent = open ? 'Close' : 'Menu';
  navigation.hidden = mobile.matches && !open;
  header.classList.toggle('open', open);
}
setMenu();
mobile.addEventListener('change', () => setMenu());
menuButton.addEventListener('click', () => setMenu(navigation.hidden));
navigation.querySelectorAll('a[href^="#"]').forEach((link) => {
  link.addEventListener('click', () => { if (mobile.matches) setMenu(); });
});
header.addEventListener('keydown', (event) => {
  if (event.key === 'Escape' && menuButton.getAttribute('aria-expanded') === 'true') { setMenu(); menuButton.focus(); }
});
const onScroll = () => header.classList.toggle('scrolled', window.scrollY > 40);
onScroll();
window.addEventListener('scroll', onScroll, { passive: true });

// ---------- count-up numbers ----------
function countUp(el) {
  const target = Number(el.dataset.count);
  if (reduceMotion || !Number.isFinite(target)) return;
  const start = performance.now();
  const dur = 1400;
  const tick = (now) => {
    const t = Math.min(1, (now - start) / dur);
    el.textContent = Math.round(target * (1 - Math.pow(1 - t, 3)));
    if (t < 1) requestAnimationFrame(tick);
  };
  el.textContent = '0';
  requestAnimationFrame(tick);
}

// ---------- reveal on scroll (with sibling stagger) ----------
const revealables = document.querySelectorAll('[data-reveal]');
revealables.forEach((el) => {
  const siblings = [...el.parentElement.children].filter((c) => c.hasAttribute('data-reveal'));
  el.style.setProperty('--d', Math.min(siblings.indexOf(el), 8));
});
const counted = new WeakSet();
const io = new IntersectionObserver((entries) => {
  entries.forEach((entry) => {
    if (!entry.isIntersecting) return;
    const el = entry.target;
    el.classList.add('in');
    el.querySelectorAll('[data-count]').forEach((n) => { if (!counted.has(n)) { counted.add(n); countUp(n); } });
    if (el.matches('[data-count]') && !counted.has(el)) { counted.add(el); countUp(el); }
    io.unobserve(el);
  });
}, { threshold: 0.12, rootMargin: '0px 0px -40px 0px' });
revealables.forEach((el) => io.observe(el));
// hero numbers count on load
document.querySelectorAll('.hero [data-count]').forEach((n) => { counted.add(n); setTimeout(() => countUp(n), 500); });

// visibility helper: run callbacks only while a section is on screen
function whileVisible(el, onShow, onHide) {
  new IntersectionObserver(([e]) => (e.isIntersecting ? onShow() : onHide && onHide()), { threshold: 0.25 }).observe(el);
}

// ---------- hero app mock: cycling visit highlight + notifications ----------
const visitRows = document.querySelectorAll('.visits li');
const toast = document.querySelector('.toast');
const toastText = document.querySelector('[data-toast]');
const messages = [
  'Visit window opens tomorrow · P-014',
  'Visit dates updated for P-022',
  'New assignment: confirm Day 15 visits',
  'Enrollment visit confirmed · P-031',
  'Schedule updated after a recorded event',
];
let heroTimer = null;
let heroStep = 0;
function heroTick() {
  visitRows.forEach((r, i) => r.classList.toggle('hl', i === heroStep % visitRows.length));
  if (heroStep > 0) {
    toastText.textContent = messages[heroStep % messages.length];
    toast.classList.remove('swap'); void toast.offsetWidth; toast.classList.add('swap');
  }
  heroStep += 1;
}
if (!reduceMotion) {
  whileVisible(document.querySelector('.hero'), () => { if (!heroTimer) { heroTick(); heroTimer = setInterval(heroTick, 2600); } }, () => { clearInterval(heroTimer); heroTimer = null; });
}

// ---------- selectable groups (ecosystem, lifecycle) with optional autoplay ----------
document.querySelectorAll('[data-switch]').forEach((section) => {
  const choices = [...section.querySelectorAll('[data-choice]')];
  const title = section.querySelector('[data-choice-title]');
  const detail = section.querySelector('[data-choice-detail]');
  const status = section.querySelector('[data-choice-status]');
  const num = section.querySelector('[data-choice-num]');
  const iconUse = section.querySelector('[data-choice-icon]');
  const card = (title && title.closest('.eco-detail, .stage-card')) || null;
  const timerBar = section.querySelector('.eco-timer span');
  const fill = section.querySelector('.track-fill');
  const playBtn = section.querySelector('[data-play]');
  const lines = section.querySelectorAll('.eco-lines path');
  const delay = Number(section.dataset.autoplay) || 0;
  let index = Math.max(0, choices.findIndex((c) => c.getAttribute('aria-pressed') === 'true'));
  let timer = null;
  let playing = !!delay && !reduceMotion;
  let visible = false;

  function show(i, animate = true) {
    index = (i + choices.length) % choices.length;
    const choice = choices[index];
    choices.forEach((item, k) => {
      item.setAttribute('aria-pressed', String(k === index));
      const li = item.closest('li');
      if (li) { li.classList.toggle('past', k < index); li.classList.toggle('current', k === index); }
    });
    title.textContent = (choice.querySelector('.t') || choice).textContent.trim();
    detail.textContent = choice.dataset.detail;
    if (status) {
      const text = choice.dataset.status || '';
      status.hidden = !text;
      status.textContent = text;
      status.classList.toggle('live', text === 'Live');
    }
    if (num) num.textContent = String(index + 1).padStart(2, '0');
    if (iconUse && choice.dataset.icon) iconUse.setAttribute('href', '#' + choice.dataset.icon);
    lines.forEach((p, k) => p.classList.toggle('on', String(k) === choice.dataset.line));
    if (fill) fill.style.setProperty('--prog', choices.length > 1 ? index / (choices.length - 1) : 0);
    if (card && animate) { card.classList.remove('swap'); void card.offsetWidth; card.classList.add('swap'); }
    if (timerBar) {
      timerBar.classList.remove('run');
      if (playing && visible) { timerBar.style.setProperty('--dur', delay + 'ms'); void timerBar.offsetWidth; timerBar.classList.add('run'); }
    }
  }
  function schedule() {
    clearInterval(timer);
    timer = null;
    if (playing && visible) timer = setInterval(() => show(index + 1), delay);
  }
  function setPlaying(on) {
    playing = on;
    if (playBtn) { playBtn.textContent = on ? 'Pause' : 'Play'; playBtn.setAttribute('aria-pressed', String(on)); }
    schedule();
    show(index, false);
  }
  choices.forEach((choice, k) => choice.addEventListener('click', () => { setPlaying(false); show(k); }));
  if (playBtn) {
    if (!delay || reduceMotion) playBtn.hidden = true;
    playBtn.addEventListener('click', () => setPlaying(!playing));
  }
  show(index, false);
  if (delay && !reduceMotion) {
    whileVisible(section, () => { visible = true; schedule(); show(index, false); }, () => { visible = false; schedule(); });
  }
});

// ---------- feature filters ----------
const featureList = document.querySelector('[data-features]');
const features = [...featureList.querySelectorAll('.feature')];
document.querySelectorAll('[data-filter]').forEach((btn, _, all) => {
  btn.addEventListener('click', () => {
    all.forEach((b) => b.setAttribute('aria-pressed', String(b === btn)));
    const f = btn.dataset.filter;
    let k = 0;
    features.forEach((card) => {
      const show = card.dataset.cat === 'always' || f === 'all' || (f === 'live' ? card.classList.contains('live') : card.dataset.cat === f);
      card.hidden = !show;
      card.classList.remove('pop');
      if (show && !reduceMotion) { card.style.setProperty('--k', k++); void card.offsetWidth; card.classList.add('pop'); }
    });
  });
});

// ---------- AI pipeline: replay while visible ----------
const pipeline = document.querySelector('[data-pipeline]');
pipeline.querySelectorAll('.mini-soa i.m').forEach((m, k) => m.style.setProperty('--k', k));
let pipeTimer = null;
function runPipeline() { pipeline.classList.remove('run'); void pipeline.offsetWidth; pipeline.classList.add('run'); }
if (reduceMotion) {
  pipeline.classList.add('run');
} else {
  whileVisible(pipeline, () => { if (!pipeTimer) { runPipeline(); pipeTimer = setInterval(runPipeline, 9000); } }, () => { clearInterval(pipeTimer); pipeTimer = null; });
}

// ---------- visit planner ----------
const DAY = 86_400_000;
const startDate = document.querySelector('#schedule-date');
const dateStatus = document.querySelector('#schedule-status');
const delayToggle = document.querySelector('#delay-toggle');
const delayNote = document.querySelector('#delay-note');
const planner = document.querySelector('[data-windows]');
const full = new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' });
const short = new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', timeZone: 'UTC' });
const dayOnly = new Intl.DateTimeFormat('en-GB', { day: 'numeric', timeZone: 'UTC' });
const monthOf = (t) => new Date(t).getUTCMonth();
const range = (a, b) => (monthOf(a) === monthOf(b) ? `${dayOnly.format(a)}–${short.format(b)}` : `${short.format(a)}–${short.format(b)}`);

function updateDates() {
  const start = startDate.valueAsNumber;
  const valid = startDate.validity.valid && Number.isFinite(start);
  const delayed = delayToggle.getAttribute('aria-pressed') === 'true';
  planner.querySelectorAll('[data-offset]').forEach((el) => {
    if (!valid) { el.textContent = '—'; return; }
    const shift = delayed && el.hasAttribute('data-shift') ? 3 : 0;
    const target = start + (Number(el.dataset.offset) + shift) * DAY;
    if (el.dataset.end) el.textContent = range(target, start + Number(el.dataset.end) * DAY);
    else if (el.dataset.window) { const w = Number(el.dataset.window) * DAY; el.textContent = range(target - w, target + w); }
    else el.textContent = short.format(target);
  });
  return valid;
}
startDate.addEventListener('input', () => {
  const valid = updateDates();
  dateStatus.textContent = valid ? `Visit dates updated for Day 1 on ${full.format(startDate.valueAsNumber)}.` : 'Enter a valid Day 1 date to calculate visit dates.';
});
delayToggle.addEventListener('click', () => {
  const on = delayToggle.getAttribute('aria-pressed') !== 'true';
  delayToggle.setAttribute('aria-pressed', String(on));
  planner.classList.toggle('delayed', on);
  updateDates();
  delayNote.textContent = on
    ? 'Dose delay recorded: Day 15 and Day 28 moved 3 days later. Screening, Day 1 and Day 8 stay where they were.'
    : 'Visits after an event move with it. Earlier visits stay where they are.';
  dateStatus.textContent = delayNote.textContent;
});
updateDates();

// ---------- ecosystem: pause SVG motion for reduced-motion users ----------
const ecoSvg = document.querySelector('.eco-lines');
if (reduceMotion && ecoSvg && ecoSvg.pauseAnimations) ecoSvg.pauseAnimations();

// ---------- dialogs ----------
document.querySelectorAll('[data-dialog]').forEach((link) => {
  const dialog = document.getElementById(link.dataset.dialog);
  link.addEventListener('click', (event) => {
    if (!dialog || typeof dialog.showModal !== 'function') return;
    event.preventDefault();
    if (mobile.matches) setMenu();
    dialog.showModal();
  });
});
document.querySelectorAll('.info-dialog').forEach((dialog) => {
  dialog.addEventListener('click', (event) => { if (event.target === dialog) dialog.close(); });
});

// ---------- contact form (sends through /api/contact, which emails via Brevo) ----------
const contactDialog = document.getElementById('contact-dialog');
const contactForm = document.getElementById('contact-form');
const cfDone = contactDialog.querySelector('[data-cf-done]');
const cfDoneText = contactDialog.querySelector('[data-cf-done-text]');
const cfStatus = contactDialog.querySelector('[data-cf-status]');
const cfSubmit = contactDialog.querySelector('[data-cf-submit]');
const cfMsgHint = contactDialog.querySelector('[data-msg-hint]');
const SUPPORT = 'connect@mytrialboard.com';
const typeLabels = { demo: 'Request a demo', interest: 'Register interest', contact: 'General question', hospital: 'Hospital readiness', feature: 'Suggest a feature' };
let openedAt = 0;

function setType(type) {
  const radio = contactForm.querySelector(`input[name="type"][value="${type}"]`) || contactForm.querySelector('input[name="type"]');
  radio.checked = true;
  syncType();
}
function syncType() {
  const isFeature = contactForm.elements.type.value === 'feature';
  contactForm.elements.message.required = isFeature;
  cfMsgHint.textContent = isFeature ? 'required' : 'optional';
}
contactForm.querySelectorAll('input[name="type"]').forEach((r) => r.addEventListener('change', syncType));

function clearErrors() {
  contactForm.querySelectorAll('.cf-field.bad').forEach((f) => f.classList.remove('bad'));
  contactForm.querySelectorAll('[data-err]').forEach((e) => { e.textContent = ''; });
  cfStatus.hidden = true;
}
function showFieldError(name, text) {
  const err = contactForm.querySelector(`[data-err="${name}"]`);
  if (err) { err.textContent = text; err.closest('.cf-field').classList.add('bad'); }
}

function openContact(type) {
  clearErrors();
  contactForm.hidden = false;
  cfDone.hidden = true;
  setType(type);
  if (mobile.matches) setMenu();
  openedAt = Date.now();
  if (typeof contactDialog.showModal === 'function') contactDialog.showModal();
  else contactDialog.setAttribute('open', '');
  setTimeout(() => contactForm.elements.name.focus(), 60);
}

document.querySelectorAll('[data-contact]').forEach((el) => {
  el.addEventListener('click', (event) => {
    event.preventDefault();
    openContact(el.dataset.contact);
  });
});
contactDialog.querySelector('[data-cf-close]').addEventListener('click', () => contactDialog.close());
contactDialog.addEventListener('click', (event) => { if (event.target === contactDialog) contactDialog.close(); });

function mailtoFallback(data) {
  const body = [
    `Request: ${typeLabels[data.type] || data.type}`, `Name: ${data.name}`, `Email: ${data.email}`,
    data.organization && `Organization: ${data.organization}`, data.role && `Role: ${data.role}`,
    data.phone && `Phone: ${data.phone}`, data.message && `\n${data.message}`,
  ].filter(Boolean).join('\n');
  return `mailto:${SUPPORT}?subject=${encodeURIComponent(`MTB: ${typeLabels[data.type] || 'Enquiry'}`)}&body=${encodeURIComponent(body)}`;
}

contactForm.addEventListener('submit', async (event) => {
  event.preventDefault();
  clearErrors();

  const f = contactForm.elements;
  let firstBad = null;
  if (f.name.value.trim().length < 2) { showFieldError('name', 'Enter your name.'); firstBad = firstBad || f.name; }
  if (!f.email.value.trim() || !f.email.checkValidity()) { showFieldError('email', 'Enter a valid email address, like name@hospital.org.'); firstBad = firstBad || f.email; }
  if (f.message.required && f.message.value.trim().length < 5) { showFieldError('message', 'Tell us what you would like MTB to do.'); firstBad = firstBad || f.message; }
  if (firstBad) { firstBad.focus(); return; }

  const data = {
    type: f.type.value,
    name: f.name.value.trim(),
    email: f.email.value.trim(),
    organization: f.organization.value.trim(),
    role: f.role.value,
    phone: f.phone.value.trim(),
    message: f.message.value.trim(),
    website: f.website.value,
    elapsed: Date.now() - openedAt,
  };

  cfSubmit.disabled = true;
  cfSubmit.innerHTML = '<span class="spin" aria-hidden="true"></span>Sending…';
  try {
    if (location.protocol === 'file:') throw new Error('offline preview');
    const res = await fetch('/api/contact', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify(data),
    });
    const result = await res.json().catch(() => ({}));
    if (res.status === 422 && result.fields) {
      Object.entries(result.fields).forEach(([k, v]) => showFieldError(k, v));
      return;
    }
    if (!res.ok || !result.ok) throw new Error(result.error || `HTTP ${res.status}`);

    cfDoneText.textContent = result.confirmation === false
      ? `Thanks, ${data.name}. Our team has your details and will reply to ${data.email}.`
      : `Thanks, ${data.name}. Our team has your details, and we’ve sent a confirmation to ${data.email}.`;
    contactForm.reset();
    contactForm.hidden = true;
    cfDone.hidden = false;
    cfDone.focus();
  } catch (err) {
    cfStatus.innerHTML = '';
    cfStatus.append('Your request couldn’t be sent right now. ');
    const a = document.createElement('a');
    a.href = mailtoFallback(data);
    a.textContent = `Email it to ${SUPPORT} instead`;
    cfStatus.append(a, '. Your details are already filled in.');
    cfStatus.hidden = false;
  } finally {
    cfSubmit.disabled = false;
    cfSubmit.textContent = 'Send request';
  }
});
