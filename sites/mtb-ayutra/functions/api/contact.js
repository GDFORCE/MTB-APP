// Cloudflare Pages Function: POST /api/contact
// Receives the website contact form and sends two emails through Brevo:
//   1. the full details to your team (Reply-To = the person, so you can just hit Reply)
//   2. a short confirmation to the person
//
// Settings (Cloudflare Pages > Settings > Variables and Secrets):
//   BREVO_API_KEY  (secret, required)  Brevo > SMTP & API > API keys
//   SENDER_EMAIL   (required)          a sender verified in Brevo, e.g. connect@mytrialboard.com
//   SENDER_NAME    (optional)          defaults to "MTB by Ayutra"
//   TEAM_EMAIL     (optional)          where submissions go; comma-separate several; defaults to SENDER_EMAIL
//   ALLOWED_ORIGIN (optional)          e.g. https://mytrialboard.com — rejects posts from other sites

const BREVO_URL = 'https://api.brevo.com/v3/smtp/email';

const TYPES = {
  demo: 'Demo request',
  interest: 'Registered interest',
  contact: 'General enquiry',
  hospital: 'Hospital readiness enquiry',
  feature: 'Feature suggestion',
};

const ROLES = [
  'Sponsor', 'CRO', 'SMO', 'Hospital / institution', 'Principal investigator',
  'Research team / coordinator', 'Ethics committee', 'Patient', 'Other',
];

const EMAIL_RE = /^[^\s@<>()",;:]+@[^\s@<>()",;:]+\.[^\s@<>()",;:]{2,}$/;

const json = (status, body) => new Response(JSON.stringify(body), {
  status,
  headers: { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store' },
});

// single-line text: trim, collapse whitespace, cap length
const line = (v, max) => (typeof v === 'string' ? v.replace(/\s+/g, ' ').trim().slice(0, max) : '');
// multi-line text: keep newlines, cap length
const block = (v, max) => (typeof v === 'string' ? v.replace(/\r\n?/g, '\n').trim().slice(0, max) : '');
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

async function sendEmail(env, payload) {
  const res = await fetch(BREVO_URL, {
    method: 'POST',
    headers: { 'api-key': env.BREVO_API_KEY, 'content-type': 'application/json', accept: 'application/json' },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error(`Brevo responded ${res.status}: ${await res.text()}`);
}

export async function onRequestPost({ request, env }) {
  if (!env.BREVO_API_KEY || !env.SENDER_EMAIL) {
    console.error('contact: BREVO_API_KEY or SENDER_EMAIL is not set');
    return json(500, { error: 'not_configured' });
  }
  if (env.ALLOWED_ORIGIN) {
    const origin = request.headers.get('origin');
    const allowed = env.ALLOWED_ORIGIN.split(',').map((o) => o.trim());
    if (origin && !allowed.includes(origin)) return json(403, { error: 'forbidden' });
  }

  let data;
  try {
    data = await request.json();
  } catch {
    return json(400, { error: 'bad_request' });
  }
  if (!data || typeof data !== 'object') return json(400, { error: 'bad_request' });

  // Spam traps: a hidden field people never see, and forms submitted faster than a human could.
  // Answer "ok" so bots don't learn anything, but send nothing.
  const elapsed = Number(data.elapsed);
  if (line(data.website, 200) || (Number.isFinite(elapsed) && elapsed < 2500)) return json(200, { ok: true });

  const type = Object.hasOwn(TYPES, data.type) ? data.type : 'contact';
  const name = line(data.name, 80);
  const email = line(data.email, 160).toLowerCase();
  const organization = line(data.organization, 120);
  const role = ROLES.includes(data.role) ? data.role : '';
  const phone = line(data.phone, 40);
  const message = block(data.message, 3000);

  const fields = {};
  if (name.length < 2) fields.name = 'Enter your name.';
  if (!EMAIL_RE.test(email)) fields.email = 'Enter a valid email address.';
  if (type === 'feature' && message.length < 5) fields.message = 'Tell us what you would like MTB to do.';
  if (Object.keys(fields).length) return json(422, { error: 'invalid', fields });

  const senderName = env.SENDER_NAME || 'MTB by Ayutra';
  const sender = { name: senderName, email: env.SENDER_EMAIL };
  const team = (env.TEAM_EMAIL || env.SENDER_EMAIL).split(',').map((e) => e.trim()).filter(Boolean).map((e) => ({ email: e }));
  const label = TYPES[type];

  const rows = [
    ['Request', label], ['Name', name], ['Email', email], ['Organization', organization],
    ['Role', role], ['Phone', phone],
  ].filter(([, v]) => v);

  const teamHtml = `<!doctype html><html><body style="margin:0;padding:24px;background:#f5f7fa;font-family:Arial,Helvetica,sans-serif;color:#0e1726">
<table role="presentation" width="100%" style="max-width:600px;margin:0 auto;background:#fff;border:1px solid #d9dfe7;border-radius:12px">
<tr><td style="padding:22px 26px;border-bottom:1px solid #d9dfe7"><div style="font-size:12px;letter-spacing:1px;text-transform:uppercase;color:#1b5fc1">New website submission</div>
<div style="font-size:20px;font-weight:bold;margin-top:4px">${esc(label)} from ${esc(name)}</div></td></tr>
<tr><td style="padding:18px 26px"><table role="presentation" width="100%" style="font-size:14px;border-collapse:collapse">
${rows.map(([k, v]) => `<tr><td style="padding:7px 0;color:#6b7587;width:130px;vertical-align:top">${esc(k)}</td><td style="padding:7px 0">${esc(v)}</td></tr>`).join('')}
</table>
${message ? `<div style="margin-top:14px;padding:14px 16px;background:#f5f7fa;border-radius:8px;font-size:14px;line-height:1.5;white-space:pre-wrap">${esc(message)}</div>` : ''}
<p style="margin:18px 0 0;font-size:12px;color:#6b7587">Reply to this email to answer ${esc(name)} directly.</p></td></tr></table></body></html>`;

  const teamText = `${label} from ${name}\n\n${rows.map(([k, v]) => `${k}: ${v}`).join('\n')}${message ? `\n\nMessage:\n${message}` : ''}\n`;

  // The confirmation deliberately does NOT repeat the free-text message, so the form
  // can't be used to send arbitrary content to arbitrary addresses.
  const confirmHtml = `<!doctype html><html><body style="margin:0;padding:24px;background:#f5f7fa;font-family:Arial,Helvetica,sans-serif;color:#0e1726">
<table role="presentation" width="100%" style="max-width:560px;margin:0 auto;background:#fff;border:1px solid #d9dfe7;border-radius:12px">
<tr><td style="padding:26px 28px">
<div style="font-size:20px;font-weight:bold;margin-bottom:12px">We received your request</div>
<p style="font-size:15px;line-height:1.6;margin:0 0 12px">Hi ${esc(name)},</p>
<p style="font-size:15px;line-height:1.6;margin:0 0 12px">Thank you for contacting MTB. We have your <strong>${esc(label.toLowerCase())}</strong> and someone from our team will get back to you at this address.</p>
<p style="font-size:15px;line-height:1.6;margin:0">If you need to add anything, reply to this email.</p>
</td></tr>
<tr><td style="padding:16px 28px;border-top:1px solid #d9dfe7;font-size:12px;color:#6b7587">MTB (My Trial Board), a product of Ayutra Integrated Medtech Private Limited.<br>You are receiving this because this address was entered in the contact form on our website.</td></tr>
</table></body></html>`;

  const confirmText = `Hi ${name},\n\nThank you for contacting MTB. We have your ${label.toLowerCase()} and someone from our team will get back to you at this address.\n\nIf you need to add anything, reply to this email.\n\nMTB (My Trial Board), a product of Ayutra Integrated Medtech Private Limited.\nYou are receiving this because this address was entered in the contact form on our website.\n`;

  try {
    await sendEmail(env, {
      sender,
      to: team,
      replyTo: { email, name },
      subject: `[MTB] ${label}: ${name}${organization ? ` (${organization})` : ''}`,
      htmlContent: teamHtml,
      textContent: teamText,
      tags: ['website-contact', type],
    });
  } catch (err) {
    console.error('contact: team email failed', err);
    return json(502, { error: 'send_failed' });
  }

  try {
    await sendEmail(env, {
      sender,
      to: [{ email, name }],
      replyTo: team[0],
      subject: 'We received your request: MTB by Ayutra',
      htmlContent: confirmHtml,
      textContent: confirmText,
      tags: ['website-confirmation', type],
    });
  } catch (err) {
    // The team already has the request; a failed confirmation shouldn't show the person an error.
    console.error('contact: confirmation email failed', err);
    return json(200, { ok: true, confirmation: false });
  }

  return json(200, { ok: true, confirmation: true });
}

export function onRequest() {
  return json(405, { error: 'method_not_allowed' });
}
