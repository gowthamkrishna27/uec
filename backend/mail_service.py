import html
import json
import logging
import re
import smtplib
import ssl
import time
from email.message import EmailMessage
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import anyio
import httpx

from .config import BASE_DIR, Settings

logger = logging.getLogger("uec.mail")

DEFAULT_SENT_LOG_PATH = BASE_DIR / ".approval_mail_sent.json"
DEFAULT_ROOM_SENT_LOG_PATH = BASE_DIR / ".room_mail_sent.json"
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def is_valid_email(value: str) -> bool:
    return bool(EMAIL_PATTERN.match((value or "").strip()))


def load_sent_log(path: Path = DEFAULT_SENT_LOG_PATH) -> Dict[str, Dict[str, Any]]:
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            return raw
    except Exception as exc:
        logger.warning("Could not read sent mail log %s: %s", path, exc)
    return {}


def save_sent_log(data: Dict[str, Dict[str, Any]], path: Path = DEFAULT_SENT_LOG_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")


def mark_sent_in_log(
    reg: Dict[str, Any],
    path: Path = DEFAULT_SENT_LOG_PATH,
    sent_map: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Dict[str, Dict[str, Any]]:
    log_data = sent_map if sent_map is not None else load_sent_log(path)
    reg_id = str(reg.get("id") or "")
    if reg_id:
        log_data[reg_id] = {
            "email": str(reg.get("userEmail") or "").strip(),
            "teamName": str(reg.get("teamName") or "").strip(),
            "tournamentId": str(reg.get("tournamentId") or "").strip(),
            "sentAt": int(time.time() * 1000),
        }
        save_sent_log(log_data, path)
    return log_data


UEC_LOGO_URL = "https://uec.pages.dev/img/UEC-logo.png"


def _render_uec_email_html(
    kicker: str,
    heading: str,
    intro_html: str,
    rows: list,
    cta_label: str = "View E-Ticket & Room Details",
    cta_url: str = "https://uec.pages.dev/tournaments.html",
) -> str:
    def _row(label: str, value: str, highlight: bool = False) -> str:
        val_style = (
            "color:#dc2626;font-size:15px;font-weight:700;letter-spacing:0.3px;"
            if highlight
            else "color:#0f172a;font-size:13.5px;font-weight:600;"
        )
        return (
            "<tr>"
            f'<td style="padding:10px 14px;border-bottom:1px solid #f1f5f9;color:#64748b;font-size:13px;width:36%;">{html.escape(label)}</td>'
            f'<td style="padding:10px 14px;border-bottom:1px solid #f1f5f9;{val_style}">{html.escape(value)}</td>'
            "</tr>"
        )

    rows_html = "".join(
        _row(item[0], item[1], item[2] if len(item) > 2 else False) for item in rows
    )
    return f"""<!doctype html>
<html>
<body style="margin:0;padding:32px 16px;background-color:#f8fafc;color:#0f172a;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Inter,Arial,sans-serif;">
  <table role="presentation" cellpadding="0" cellspacing="0" width="100%" style="max-width:540px;margin:0 auto;background-color:#ffffff;border:1px solid #e2e8f0;border-radius:12px;overflow:hidden;">
    <tr>
      <td style="padding:20px 26px;border-bottom:1px solid #f1f5f9;">
        <table role="presentation" cellpadding="0" cellspacing="0" width="100%">
          <tr>
            <td style="width:44px;vertical-align:middle;">
              <img src="{UEC_LOGO_URL}" alt="UEC" width="36" height="36" style="display:block;border:0;width:36px;height:36px;object-fit:contain;">
            </td>
            <td style="vertical-align:middle;padding-left:10px;">
              <div style="font-size:13px;font-weight:700;color:#0f172a;letter-spacing:-0.01em;">UNITE ESPORTS COMMUNITY</div>
              <div style="font-size:11px;font-weight:600;color:#dc2626;letter-spacing:0.06em;text-transform:uppercase;margin-top:2px;">{html.escape(kicker)}</div>
            </td>
          </tr>
        </table>
      </td>
    </tr>
    <tr>
      <td style="padding:24px 26px 26px;">
        <h2 style="margin:0 0 8px;font-size:20px;font-weight:700;letter-spacing:-0.02em;color:#0f172a;">{html.escape(heading)}</h2>
        <p style="margin:0 0 20px;font-size:14px;line-height:1.6;color:#475569;">
          {intro_html}
        </p>
        <table role="presentation" cellpadding="0" cellspacing="0" width="100%" style="border-collapse:collapse;background-color:#fcfcfd;border:1px solid #e2e8f0;border-radius:8px;overflow:hidden;">
          {rows_html}
        </table>
        <div style="margin-top:22px;">
          <a href="{html.escape(cta_url)}" style="display:inline-block;padding:11px 20px;background-color:#dc2626;color:#ffffff;text-decoration:none;border-radius:8px;font-size:13px;font-weight:600;">
            {html.escape(cta_label)}
          </a>
        </div>
      </td>
    </tr>
    <tr>
      <td style="padding:14px 26px;background-color:#f8fafc;border-top:1px solid #f1f5f9;font-size:11.5px;color:#64748b;text-align:center;">
        Unite Esports Community (UEC) &middot; PLAY. COMPETE. UNITE.
      </td>
    </tr>
  </table>
</body>
</html>"""


def build_approval_email_content(
    registration: Dict[str, Any],
    tournament: Optional[Dict[str, Any]] = None,
) -> Tuple[str, str, str]:
    """Build (subject, text_body, html_body) for a squad approval email."""
    team_name = str(registration.get("teamName") or "Squad").strip()
    captain_ign = str(registration.get("captainIgn") or registration.get("userName") or "Captain").strip()
    in_game_id = str(registration.get("inGameId") or "—").strip()
    squad_players = str(registration.get("squadPlayers") or "").strip()
    pass_code = str(registration.get("passCode") or "").strip()
    payment_status = str(registration.get("paymentStatus") or "Approved").strip()
    payment_ref = str(registration.get("paymentRef") or "").strip()

    t_title = str((tournament or {}).get("title") or registration.get("tournamentTitle") or "UEC Tournament").strip()
    t_game = str((tournament or {}).get("game") or registration.get("game") or "Esports").strip()
    t_schedule = str((tournament or {}).get("schedule") or "TBA").strip()
    t_prize = str((tournament or {}).get("prize") or "").strip()

    subject = f"[UEC] Slot Approved: {team_name} — {t_title}"

    lines = [
        f"Hello {captain_ign},",
        "",
        f"Your squad registration for {t_title} ({t_game}) has been APPROVED.",
        "",
        f"Team Name: {team_name}",
        f"Captain IGN: {captain_ign}",
        f"In-Game UID: {in_game_id}",
    ]
    if squad_players:
        lines.append(f"Roster: {squad_players}")
    lines.append(f"Schedule: {t_schedule}")
    if t_prize:
        lines.append(f"Prize Pool: {t_prize}")
    if pass_code:
        lines.append(f"E-Ticket Pass Code: {pass_code}")
    lines.append(f"Payment: {payment_status}" + (f" ({payment_ref})" if payment_ref else ""))
    lines.extend(
        [
            "",
            "You can view your E-Ticket Pass and room credentials (once released) at:",
            "https://uec.pages.dev/tournaments.html",
            "",
            "See you in the lobby,",
            "Unite Esports Community (UEC)",
        ]
    )
    text_body = "\n".join(lines)

    rows = [
        ("Tournament", f"{t_title} ({t_game})"),
        ("Schedule", t_schedule),
        ("Team Name", team_name),
        ("Captain IGN", captain_ign),
        ("In-Game UID", in_game_id),
    ]
    if squad_players:
        rows.append(("Roster", squad_players))
    if t_prize:
        rows.append(("Prize Pool", t_prize))
    if pass_code:
        rows.append(("Pass Code", pass_code))
    rows.append(("Payment", f"{payment_status}" + (f" ({payment_ref})" if payment_ref else "")))

    intro_html = (
        f"Hi <strong>{html.escape(captain_ign)}</strong>, your squad "
        f"<strong>{html.escape(team_name)}</strong> is confirmed for "
        f"<strong>{html.escape(t_title)}</strong>."
    )
    html_body = _render_uec_email_html(
        kicker="Unite Esports Community",
        heading="Squad Slot Approved",
        intro_html=intro_html,
        rows=rows,
    )
    return subject, text_body, html_body


def build_room_credentials_email_content(
    registration: Dict[str, Any],
    tournament: Optional[Dict[str, Any]],
    room_id: str,
    room_password: str,
) -> Tuple[str, str, str]:
    """Build (subject, text_body, html_body) for a Room ID & Password release email."""
    team_name = str(registration.get("teamName") or "Squad").strip()
    captain_ign = str(registration.get("captainIgn") or registration.get("userName") or "Captain").strip()
    t_title = str((tournament or {}).get("title") or registration.get("tournamentTitle") or "UEC Tournament").strip()
    t_game = str((tournament or {}).get("game") or registration.get("game") or "Esports").strip()
    t_schedule = str((tournament or {}).get("schedule") or "TBA").strip()

    subject = f"[UEC] Room ID & Password: {t_title} — {team_name}"
    text_body = "\n".join(
        [
            f"Hello {captain_ign},",
            "",
            f"Room credentials for {t_title} ({t_game}) are now LIVE for squad {team_name}.",
            "",
            f"Room ID: {room_id}",
            f"Password: {room_password}",
            f"Schedule: {t_schedule}",
            "",
            "Please join the custom room before match start. Do not share these credentials outside your registered squad.",
            "View your E-Ticket & lobby details at: https://uec.pages.dev/tournaments.html",
            "",
            "Good luck,",
            "Unite Esports Community (UEC)",
        ]
    )

    rows = [
        ("Room ID", room_id, True),
        ("Password", room_password, True),
        ("Tournament", f"{t_title} ({t_game})"),
        ("Team Name", team_name),
        ("Captain IGN", captain_ign),
        ("Schedule", t_schedule),
    ]
    intro_html = (
        f"Hi <strong>{html.escape(captain_ign)}</strong>, your match lobby for "
        f"<strong>{html.escape(t_title)}</strong> is ready. Please join on time and keep these details within "
        f"<strong>{html.escape(team_name)}</strong>."
    )
    html_body = _render_uec_email_html(
        kicker="Match Lobby Credentials",
        heading="Room ID & Password Released",
        intro_html=intro_html,
        rows=rows,
        cta_label="Open Tournament Dashboard",
    )
    return subject, text_body, html_body


def room_mail_key(reg_id: str, room_id: str, room_password: str) -> str:
    return f"{reg_id}:{room_id}:{room_password}"


def build_approval_email(
    registration: Dict[str, Any],
    tournament: Optional[Dict[str, Any]] = None,
    from_addr: str = "uniteesportscommunity@gmail.com",
) -> EmailMessage:
    """Build a multipart plain-text + HTML EmailMessage for SMTP delivery."""
    to_email = str(registration.get("userEmail") or "").strip()
    subject, text_body, html_body = build_approval_email_content(registration, tournament=tournament)
    return _build_email_message(to_email, subject, text_body, html_body, from_addr)


def _build_email_message(
    to_email: str,
    subject: str,
    text_body: str,
    html_body: str,
    from_addr: str,
) -> EmailMessage:
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = from_addr
    msg["To"] = to_email
    msg.set_content(text_body)
    msg.add_alternative(html_body, subtype="html")
    return msg


def _send_via_mail_webhook(
    to_email: str,
    subject: str,
    text_body: str,
    html_body: str,
    cfg: Settings,
) -> Dict[str, Any]:
    payload: Dict[str, Any] = {
        "to": to_email,
        "subject": subject,
        "textBody": text_body,
        "htmlBody": html_body,
        "senderName": "Unite Esports Community (UEC)",
    }
    if cfg.mail_webhook_secret:
        payload["secret"] = cfg.mail_webhook_secret

    try:
        with httpx.Client(timeout=20.0, follow_redirects=True) as client:
            resp = client.post(cfg.mail_webhook_url, json=payload)
        if resp.status_code >= 400:
            return {
                "ok": False,
                "provider": "webhook",
                "skipped": False,
                "error": f"Webhook HTTP {resp.status_code}: {resp.text[:200]}",
            }
        try:
            body = resp.json()
            if isinstance(body, dict) and body.get("ok") is False:
                return {
                    "ok": False,
                    "provider": "webhook",
                    "skipped": False,
                    "error": str(body.get("error") or "Webhook rejected request"),
                }
        except ValueError:
            pass
        return {"ok": True, "provider": "webhook", "to": to_email}
    except Exception as exc:
        logger.warning("Failed to send approval email via webhook to %s: %s", to_email, exc)
        return {"ok": False, "provider": "webhook", "skipped": False, "error": str(exc)}


def _deliver_email_sync(
    to_email: str,
    subject: str,
    text_body: str,
    html_body: str,
    cfg: Settings,
) -> Dict[str, Any]:
    if not is_valid_email(to_email):
        return {"ok": False, "skipped": True, "reason": "missing_or_invalid_email"}
    if not cfg.mail_enabled:
        return {"ok": False, "skipped": True, "reason": "mail_unconfigured"}

    if cfg.mail_webhook_enabled:
        return _send_via_mail_webhook(to_email, subject, text_body, html_body, cfg)

    sender = cfg.smtp_from or cfg.smtp_user
    if "<" not in sender:
        sender = f"Unite Esports Community <{sender}>"

    msg = _build_email_message(to_email, subject, text_body, html_body, from_addr=sender)
    context = ssl.create_default_context()

    try:
        if cfg.smtp_use_ssl:
            with smtplib.SMTP_SSL(cfg.smtp_host, cfg.smtp_port, timeout=20, context=context) as server:
                server.login(cfg.smtp_user, cfg.smtp_password)
                server.send_message(msg)
        else:
            with smtplib.SMTP(cfg.smtp_host, cfg.smtp_port, timeout=20) as server:
                server.ehlo()
                server.starttls(context=context)
                server.ehlo()
                server.login(cfg.smtp_user, cfg.smtp_password)
                server.send_message(msg)
        return {"ok": True, "provider": "smtp", "to": to_email}
    except Exception as exc:
        logger.warning("Failed to send email via SMTP to %s: %s", to_email, exc)
        return {"ok": False, "provider": "smtp", "skipped": False, "error": str(exc)}


def send_approval_email_sync(
    registration: Dict[str, Any],
    tournament: Optional[Dict[str, Any]],
    cfg: Settings,
) -> Dict[str, Any]:
    """Send an approval email via Apps Script webhook (preferred if configured) or SMTP."""
    to_email = str(registration.get("userEmail") or "").strip()
    subject, text_body, html_body = build_approval_email_content(registration, tournament=tournament)
    return _deliver_email_sync(to_email, subject, text_body, html_body, cfg)


async def send_approval_email(
    registration: Dict[str, Any],
    tournament: Optional[Dict[str, Any]],
    cfg: Settings,
) -> Dict[str, Any]:
    """Send an approval email off the async event loop."""
    return await anyio.to_thread.run_sync(send_approval_email_sync, registration, tournament, cfg)


def send_room_credentials_email_sync(
    registration: Dict[str, Any],
    tournament: Optional[Dict[str, Any]],
    room_id: str,
    room_password: str,
    cfg: Settings,
) -> Dict[str, Any]:
    """Send a Room ID & Password release email via Apps Script webhook or SMTP."""
    to_email = str(registration.get("userEmail") or "").strip()
    subject, text_body, html_body = build_room_credentials_email_content(
        registration, tournament, room_id, room_password
    )
    return _deliver_email_sync(to_email, subject, text_body, html_body, cfg)


async def send_room_credentials_email(
    registration: Dict[str, Any],
    tournament: Optional[Dict[str, Any]],
    room_id: str,
    room_password: str,
    cfg: Settings,
) -> Dict[str, Any]:
    """Send a Room ID & Password release email off the async event loop."""
    return await anyio.to_thread.run_sync(
        send_room_credentials_email_sync, registration, tournament, room_id, room_password, cfg
    )
