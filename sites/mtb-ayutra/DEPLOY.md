# Deploying the MTB site to Cloudflare Pages (with the Brevo contact form)

```
mtb-ayutra/
├── dist/                    ← the website (static files)
└── functions/api/contact.js ← server function: POST /api/contact → sends emails via Brevo
```

The Brevo key lives only in Cloudflare's settings. It never appears in the website files.

## 1. Brevo (one time)

1. **Verify the sender.** Brevo → *Senders, Domains & Dedicated IPs* → add the address emails will come FROM (e.g. `no-reply@mytrialboard.com`).
   Also **authenticate the domain** there (add the DKIM/DMARC DNS records Brevo shows), otherwise emails may land in spam.
2. **Create an API key.** Brevo → *SMTP & API* → *API keys* → *Generate a new API key*. Copy it (starts with `xkeysib-`).

## 2. Deploy (from this folder)

`functions/` must sit next to `dist/` in the folder you deploy from, so always run these from `mtb-ayutra/`.

```bash
npm install -g wrangler          # once
wrangler login                   # opens the browser
wrangler pages project create mtb-ayutra --production-branch main   # once
wrangler pages deploy dist --project-name mtb-ayutra
```

Note: **dashboard drag-and-drop uploads do not include `functions/`**, so the form would not work. Use the command above, or connect a Git repo (root directory `sites/mtb-ayutra`, build output `dist`, no build command).

## 3. Settings (Cloudflare → Workers & Pages → mtb-ayutra → Settings → Variables and Secrets → Production)

| Name | Type | Value |
|---|---|---|
| `BREVO_API_KEY` | **Secret** | your Brevo API key |
| `SENDER_EMAIL` | Text | the verified sender, e.g. `no-reply@mytrialboard.com` |
| `SENDER_NAME` | Text | optional, default `MTB by Ayutra` |
| `TEAM_EMAIL` | Text | optional, where requests go (comma-separate several); default = `SENDER_EMAIL` |
| `ALLOWED_ORIGIN` | Text | optional, e.g. `https://mytrialboard.com`; rejects posts from other sites |

Or from the terminal: `wrangler pages secret put BREVO_API_KEY --project-name mtb-ayutra`.

**Deploy again after changing settings** (`wrangler pages deploy dist --project-name mtb-ayutra`); they apply to new deployments only.

## 4. Custom domain

Pages project → *Custom domains* → add `mytrialboard.com` (and `www`). HTTPS is automatic.

## 5. Check it

Open the live site → *Request a demo* → submit with your own email. You should get:
- the team email at `TEAM_EMAIL` (hit Reply to answer the person directly), and
- the "We received your request" confirmation.

If it fails, the form shows the visitor an email link with their details filled in, so no request is lost.
To see why: Pages project → *Functions* → *Real-time logs*. `not_configured` means a setting is missing; `send_failed` means Brevo refused (usually an unverified sender or a wrong key).

## Spam protection

Built in: a hidden "honeypot" field and a minimum fill time. If bots get through later, add Cloudflare Turnstile (free CAPTCHA).
