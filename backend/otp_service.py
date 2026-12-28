"""OTP delivery — production providers.

SMS  : MSG91 (India). Requires a DLT-approved OTP template, and a second one for a patient's invitation.
Email: Brevo Transactional Email API.

There is no demo / fallback path: if a channel is requested but not configured,
or the provider rejects the request, we raise so the caller fails loudly instead
of silently telling the user a code was sent. Codes are never logged.
"""
import os
import logging
import secrets
from html import escape

import requests

log = logging.getLogger("otp")

OTP_TTL_MIN = int(os.environ.get("OTP_TTL_MIN", "10"))


class OTPConfigError(RuntimeError):
    """A channel was requested but its provider isn't configured."""


class OTPDeliveryError(RuntimeError):
    """The provider accepted the request path but failed to deliver. ``whole``: nothing can be sent at all right now, not only
    this one message (the service did not answer, or refused our account)."""

    def __init__(self, message: str = "", whole: bool = False):
        super().__init__(message)
        self.whole = whole


def _whole(status: int) -> bool:
    return status in (401, 402, 403, 429) or status >= 500


def generate_code(length: int = 6) -> str:
    """Cryptographically-random numeric OTP."""
    return "".join(str(secrets.randbelow(10)) for _ in range(length))


def _require(name: str) -> str:
    val = os.environ.get(name)
    if not val:
        raise OTPConfigError(f"{name} is not configured")
    return val


# ── SMS via MSG91 ─────────────────────────────────────────────────────────────
def send_sms(phone: str, code: str) -> None:
    """Send `code` to `phone` (E.164, e.g. +9198…) via MSG91. Raises on failure."""
    authkey = _require("MSG91_AUTHKEY")
    template_id = _require("MSG91_TEMPLATE_ID")
    mobile = phone.lstrip("+").replace(" ", "")
    try:
        r = requests.post(
            "https://control.msg91.com/api/v5/otp",
            params={"template_id": template_id, "mobile": mobile, "otp": code},
            headers={"authkey": authkey, "Content-Type": "application/json"},
            timeout=15,
        )
    except requests.RequestException as e:
        log.error("MSG91 request failed for %s: %s", mobile, e)
        raise OTPDeliveryError("Could not reach the SMS provider", whole=True) from e

    ok = r.status_code == 200
    data = {}
    try:
        data = r.json()
    except ValueError:
        ok = False
    if not ok or str(data.get("type", "")).lower() == "error":
        log.error("MSG91 rejected SMS to %s: %s %s", mobile, r.status_code, data or r.text)
        raise OTPDeliveryError("The SMS provider rejected the request", whole=_whole(r.status_code))


INVITATION_SMS_VALUE_MAX = 30   # longest value a DLT template variable takes


def send_invitation_sms(phone: str, invite_code: str, organization_name: str = "") -> None:
    """Text a patient's invitation code through MSG91's own-template API. Raises on failure.

    The DLT-approved template (MSG91_INVITE_TEMPLATE_ID) has two variables, ##org## and ##code##; the approved words
    are in backend/.env.example. They never name the study: other people may read the phone.
    """
    authkey = _require("MSG91_AUTHKEY")
    template_id = _require("MSG91_INVITE_TEMPLATE_ID")
    mobile = phone.lstrip("+").replace(" ", "")
    organization = _single_line(organization_name, "your study team")[:INVITATION_SMS_VALUE_MAX].strip()
    try:
        r = requests.post(
            "https://control.msg91.com/api/v5/flow",
            headers={"authkey": authkey, "accept": "application/json", "content-type": "application/json"},
            json={"template_id": template_id, "short_url": "0",
                  "recipients": [{"mobiles": mobile, "org": organization, "code": invite_code}]},
            timeout=15,
        )
        accepted = r.status_code == 200 and str(r.json().get("type", "")).lower() == "success"
    except (requests.RequestException, ValueError, AttributeError) as e:
        log.error("Invitation SMS to ...%s failed: %s", mobile[-4:], type(e).__name__)
        raise OTPDeliveryError("Could not reach the SMS provider", whole=True) from e
    if not accepted:
        log.error("MSG91 rejected the invitation SMS to ...%s: %s", mobile[-4:], r.status_code)
        raise OTPDeliveryError("The SMS provider rejected the request", whole=_whole(r.status_code))


# ── Email via Brevo Transactional Email API ───────────────────────────────────
BREVO_EMAIL_URL = "https://api.brevo.com/v3/smtp/email"


def _send_brevo_email(*, to_email: str, subject: str, text_content: str, html_content: str) -> str:
    """Send one transactional email through Brevo and return its message ID."""
    api_key = _require("BREVO_API_KEY")
    sender_email = _require("BREVO_FROM_EMAIL")
    sender_name = os.environ.get("BREVO_FROM_NAME", "My Trial Board")
    payload = {
        "sender": {"email": sender_email, "name": sender_name},
        "to": [{"email": to_email}],
        "subject": subject,
        "textContent": text_content,
        "htmlContent": html_content,
        "tags": ["mtb-transactional"],
    }
    try:
        response = requests.post(
            BREVO_EMAIL_URL,
            headers={
                "api-key": api_key,
                "accept": "application/json",
                "content-type": "application/json",
            },
            json=payload,
            timeout=20,
        )
        response.raise_for_status()
        return response.json()["messageId"]
    except (requests.RequestException, KeyError, ValueError) as exc:
        log.error("Brevo email send to %s failed: %s", to_email, exc)
        answer = getattr(exc, "response", None)
        raise OTPDeliveryError("Could not send the email", whole=answer is None or _whole(answer.status_code)) from exc


def _single_line(value: str, fallback: str) -> str:
    """Keep user/config values from breaking the text or HTML email layout."""
    return " ".join((value or "").split()) or fallback


def build_verification_email(
    code: str,
    user_name: str = "",
    purpose: str = "registration",
    support_email: str = "",
) -> tuple[str, str, str]:
    """Return the subject, plain text, and branded HTML for an OTP email."""
    name = _single_line(user_name, "User")
    verification_code = _single_line(code, "")
    support = _single_line(
        support_email or os.environ.get("MTB_SUPPORT_EMAIL", ""),
        "support@mytrialboard.app",
    )

    if purpose == "password_recovery":
        introduction = (
            "Use the verification code below to reset your password on the "
            "MTB mobile application:"
        )
        welcome = "We received a request to reset your My Trial Board (MTB) password."
    elif purpose == "login_support":
        introduction = (
            "Use the verification code below to confirm your registered email and "
            "submit your login support ticket:"
        )
        welcome = "We received a request for help signing in to My Trial Board (MTB)."
    elif purpose == "contact_change":
        introduction = (
            "Use the verification code below to verify your new email address on the "
            "MTB mobile application:"
        )
        welcome = "We received a request to change your My Trial Board (MTB) email address."
    else:
        introduction = (
            "Use the verification code below to complete your registration on the "
            "MTB mobile application:"
        )
        welcome = "Welcome to My Trial Board (MTB)."

    subject = "Your My Trial Board verification code"
    text_content = (
        f"Dear {name},\n\n"
        f"{welcome}\n\n"
        f"{introduction}\n\n"
        f"{verification_code}\n\n"
        f"This code is valid for {OTP_TTL_MIN} minutes. For your security, do not share "
        "this code with anyone.\n\n"
        "If you did not request this code, please ignore this email or contact our "
        f"support team at {support}.\n\n"
        "Regards,\n"
        "MTB Support Team"
    )

    safe_name = escape(name)
    safe_code = escape(verification_code)
    safe_support = escape(support, quote=True)
    safe_welcome = escape(welcome)
    safe_introduction = escape(introduction)
    html_content = f"""<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>MTB Verification Code</title>
  </head>
  <body style="margin:0;padding:0;background-color:#F4E5D3;color:#2E1B33;font-family:Arial,Helvetica,sans-serif;">
    <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="width:100%;background-color:#F4E5D3;">
      <tr>
        <td align="center" style="padding:32px 16px;">
          <table role="presentation" width="600" cellspacing="0" cellpadding="0" border="0" style="width:100%;max-width:600px;background-color:#FEFAF1;border:1px solid #E6D6C5;border-radius:16px;overflow:hidden;">
            <tr>
              <td style="padding:22px 28px;background-color:#A6213F;color:#FFFFFF;">
                <div style="font-size:12px;font-weight:700;letter-spacing:1.6px;line-height:18px;">MY TRIAL BOARD</div>
                <div style="margin-top:5px;font-size:24px;font-weight:700;line-height:32px;">Verification Code</div>
              </td>
            </tr>
            <tr>
              <td style="padding:30px 28px 32px;">
                <p style="margin:0 0 20px;font-size:16px;line-height:24px;">Dear {safe_name},</p>
                <p style="margin:0 0 20px;font-size:16px;line-height:24px;">{safe_welcome}</p>
                <p style="margin:0 0 20px;font-size:16px;line-height:24px;">{safe_introduction}</p>
                <div style="margin:24px 0;color:#6B1437;font-size:32px;font-weight:700;letter-spacing:7px;line-height:40px;text-align:center;">{safe_code}</div>
                <p style="margin:0 0 20px;font-size:15px;line-height:23px;">This code is valid for <strong>{OTP_TTL_MIN} minutes</strong>. For your security, do not share this code with anyone.</p>
                <p style="margin:0 0 26px;font-size:15px;line-height:23px;color:#5F4A59;">If you did not request this code, please ignore this email or contact our support team at <a href="mailto:{safe_support}" style="color:#A6213F;font-weight:700;text-decoration:none;">{safe_support}</a>.</p>
                <p style="margin:0;font-size:15px;line-height:23px;">Regards,<br><strong>MTB Support Team</strong></p>
              </td>
            </tr>
          </table>
        </td>
      </tr>
    </table>
  </body>
</html>"""
    return subject, text_content, html_content


def send_email(
    email: str,
    code: str,
    user_name: str = "",
    purpose: str = "registration",
) -> None:
    """Send a purpose-correct branded verification email through Brevo."""
    subject, text_content, html_content = build_verification_email(
        code=code,
        user_name=user_name,
        purpose=purpose,
    )
    _send_brevo_email(
        to_email=email,
        subject=subject,
        text_content=text_content,
        html_content=html_content,
    )


def build_invitation_email(
    invite_link: str,
    recipient_name: str = "",
    inviter_name: str = "",
    organization_name: str = "",
    work: dict | None = None,
) -> tuple[str, str, str]:
    """Return the subject, plain text, and original MTB-card invite email. ``work``: the trials, role and hospitals of a new
    member (``server._invitation_work``)."""
    recipient = _single_line(recipient_name, "there")
    inviter = _single_line(inviter_name, "the MTB team")
    organization = _single_line(organization_name, "My Trial Board")
    invite_code = invite_link.rstrip("/").rsplit("/", 1)[-1].split("?", 1)[0].rsplit("#", 1)[-1]
    safe_recipient = escape(recipient)
    safe_inviter = escape(inviter)
    safe_organization = escape(organization)
    safe_code = escape(invite_code)
    subject = "You're invited to My Trial Board"
    work_text, work_html = _work_line(work or {})
    text_content = (
        f"Hi {recipient},\n\n"
        f"You've been invited by {inviter} from {organization} to join My Trial Board.\n\n"
        f"{work_text}"
        "Open the app, select Join with an invite, then enter this code:\n\n"
        f"{invite_code}\n\n"
        "This invitation expires in 3 days. If you did not expect it, you can safely ignore this email."
    )
    html_content = f"""<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>My Trial Board Invitation</title>
  </head>
  <body style="margin:0;padding:0;background-color:#F4E5D3;">
    <div style="margin:0;padding:28px 16px;background:#F4E5D3;font-family:Arial,sans-serif;color:#2E1B33;">
      <div style="max-width:560px;margin:auto;background:#FEFAF1;border-radius:18px;border:1px solid #E6D6C5;padding:28px;">
        <div style="color:#A6213F;font-size:13px;font-weight:700;letter-spacing:1px;">MY TRIAL BOARD</div>
        <h1 style="margin:12px 0 8px;font-size:24px;color:#2E1B33;">Hi {safe_recipient},</h1>
        <p style="font-size:16px;line-height:24px;">You've been invited by <strong>{safe_inviter}</strong> from <strong>{safe_organization}</strong> to join My Trial Board.</p>{work_html}
        <p style="font-size:14px;line-height:21px;">Open the app, select <strong>Join with an invite</strong>, then enter this code:</p>
        <div style="margin:20px 0;padding:16px;background:#FDE8E1;border:1px dashed #A6213F;border-radius:12px;color:#A6213F;font-size:22px;font-weight:700;letter-spacing:2px;text-align:center;">{safe_code}</div>
        <p style="font-size:14px;line-height:21px;color:#7B5F73;">This invitation expires in 3 days. If you did not expect it, you can safely ignore this email.</p>
      </div>
    </div>
  </body>
</html>"""
    return subject, text_content, html_content


def _work_line(work: dict) -> tuple[str, str]:
    """"You will work on SC-101, Sugar Care Study, as Study Coordinator." for the email, as text and as html."""
    trials = [(_single_line(t.get("protocol_id"), ""), _single_line(t.get("title"), "")) for t in work.get("trials") or []]
    if not trials and not work.get("hospitals"):
        return "", ""

    def line(strong, plain):
        named = [strong(a or b) + (f", {plain(b)}" if a and b else "") for a, b in trials]
        listed = named[0] if len(named) == 1 else f"{'; '.join(named[:-1])} and {named[-1]}" if named else ""
        role = f"{',' if listed else ''} as {strong(work['role'])}" if work.get("role") else ""
        at = f" at {plain(' and '.join(work['hospitals']))}" if work.get("hospitals") else ""
        return f"You will work{f' on {listed}' if listed else ''}{at}{role}."
    return f"{line(str, str)}\n\n", (
        f'\n        <p style="font-size:16px;line-height:24px;">{line(lambda x: f"<strong>{escape(x)}</strong>", escape)}</p>')


def send_invitation_email(
    email: str,
    invite_link: str,
    recipient_name: str = "",
    inviter_name: str = "",
    organization_name: str = "",
    work: dict | None = None,
) -> None:
    """Deliver a personalized, time-limited My Trial Board invitation code."""
    subject, text_content, html_content = build_invitation_email(
        invite_link,
        recipient_name,
        inviter_name,
        organization_name,
        work,
    )
    _send_brevo_email(
        to_email=email,
        subject=subject,
        text_content=text_content,
        html_content=html_content,
    )


def build_password_email(link: str, expires_minutes: int, new_account_name: str = "") -> tuple[str, str, str]:
    """Subject, plain text and MTB-card email with one button. ``new_account_name``: an administrator made the account."""
    days, hours = divmod(expires_minutes, 24 * 60)
    lasts = f"{days} days" if days and not hours else f"{expires_minutes} minutes"
    name = _single_line(new_account_name, "") if new_account_name else ""
    if name:
        subject, hello = "Your My Trial Board account is ready", f"Hi {name},"
        why = "The My Trial Board team made an account for you. Set your password to start."
    else:
        subject, hello = "Set your My Trial Board password", "Set a new password"
        why = "A My Trial Board administrator asked for a new password for your account."
    how = "Open this email on the phone that has the My Trial Board app."
    later = (f"This link works once, for {lasts}. If it no longer works, open the app and tap Forgot password. "
             "Do not share it. If you did not expect this email, contact support.")
    text = f"{hello}\n\n{why}\n\n{how}\n\n{link}\n\n{later}"
    html = f"""<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>{escape(subject)}</title>
  </head>
  <body style="margin:0;padding:0;background-color:#F4E5D3;">
    <div style="margin:0;padding:28px 16px;background:#F4E5D3;font-family:Arial,sans-serif;color:#2E1B33;">
      <div style="max-width:560px;margin:auto;background:#FEFAF1;border-radius:18px;border:1px solid #E6D6C5;padding:28px;">
        <div style="color:#A6213F;font-size:13px;font-weight:700;letter-spacing:1px;">MY TRIAL BOARD</div>
        <h1 style="margin:12px 0 8px;font-size:24px;color:#2E1B33;">{escape(hello)}</h1>
        <p style="font-size:16px;line-height:24px;">{why}</p>
        <p style="font-size:14px;line-height:21px;">{how}</p>
        <p style="margin:22px 0;text-align:center;"><a href="{escape(link)}" style="display:inline-block;padding:15px 34px;background:#A6213F;border-radius:12px;color:#FFFFFF;font-size:16px;font-weight:700;text-decoration:none;">Set my password</a></p>
        <p style="font-size:14px;line-height:21px;color:#7B5F73;">{later}</p>
      </div>
    </div>
  </body>
</html>"""
    return subject, text, html


def send_password_reset_email(email: str, reset_link: str, expires_minutes: int, new_account_name: str = "") -> None:
    """Deliver a single-use password setup/reset link without exposing it to admins."""
    subject, text_content, html_content = build_password_email(reset_link, expires_minutes, new_account_name)
    _send_brevo_email(to_email=email, subject=subject, text_content=text_content, html_content=html_content)
