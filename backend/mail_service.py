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

    def _row(label: str, value: str) -> str:
        return (
            "<tr>"
            f'<td style="padding:8px 12px;border-bottom:1px solid #1f2937;color:#94a3b8;font-size:13px;">{html.escape(label)}</td>'
            f'<td style="padding:8px 12px;border-bottom:1px solid #1f2937;color:#f8fafc;font-size:13px;font-weight:600;">{html.escape(value)}</td>'
            "</tr>"
        )

    rows_html = [
        _row("Tournament", f"{t_title} ({t_game})"),
        _row("Schedule", t_schedule),
        _row("Team Name", team_name),
        _row("Captain IGN", captain_ign),
        _row("In-Game UID", in_game_id),
    ]
    if squad_players:
        rows_html.append(_row("Roster", squad_players))
    if t_prize:
        rows_html.append(_row("Prize Pool", t_prize))
    if pass_code:
        rows_html.append(_row("Pass Code", pass_code))
    rows_html.append(_row("Payment", f"{payment_status}" + (f" ({payment_ref})" if payment_ref else "")))

    html_body = f"""<!doctype html>
<html>
<body style="margin:0;padding:24px;background:#090b10;color:#e2e8f0;font-family:Inter,Segoe UI,Arial,sans-serif;">
  <div style="max-width:560px;margin:0 auto;background:#0f131a;border:1px solid #1f2937;border-radius:12px;overflow:hidden;">
    <div style="padding:20px 24px;border-bottom:1px solid #1f2937;background:#131823;">
      <div style="font-size:11px;font-weight:700;letter-spacing:1.2px;color:#f43f5e;text-transform:uppercase;">Unite Esports Community</div>
      <h2 style="margin:6px 0 0;font-size:20px;color:#ffffff;">Squad Slot Approved</h2>
    </div>
    <div style="padding:20px 24px;">
      <p style="margin:0 0 16px;font-size:14px;line-height:1.6;color:#cbd5e1;">
        Hi <strong>{html.escape(captain_ign)}</strong>, your squad <strong>{html.escape(team_name)}</strong> is confirmed for <strong>{html.escape(t_title)}</strong>.
      </p>
      <table style="width:100%;border-collapse:collapse;background:#0b0e14;border:1px solid #1f2937;border-radius:8px;overflow:hidden;">
        {''.join(rows_html)}
      </table>
      <div style="margin-top:20px;text-align:center;">
        <a href="https://uec.pages.dev/tournaments.html" style="display:inline-block;padding:10px 20px;background:#e11d48;color:#ffffff;text-decoration:none;border-radius:8px;font-size:13px;font-weight:600;">
          View E-Ticket &amp; Room Details
        </a>
      </div>
    </div>
    <div style="padding:14px 24px;border-top:1px solid #1f2937;font-size:12px;color:#64748b;text-align:center;">
      Unite Esports Community (UEC) · PLAY. COMPETE. UNITE.
    </div>
  </div>
</body>
</html>"""

    return subject, text_body, html_body


def build_approval_email(
    registration: Dict[str, Any],
    tournament: Optional[Dict[str, Any]] = None,
    from_addr: str = "uniteesportscommunity@gmail.com",
) -> EmailMessage:
    """Build a multipart plain-text + HTML EmailMessage for SMTP delivery."""
    to_email = str(registration.get("userEmail") or "").strip()
    subject, text_body, html_body = build_approval_email_content(registration, tournament=tournament)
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


def send_approval_email_sync(
    registration: Dict[str, Any],
    tournament: Optional[Dict[str, Any]],
    cfg: Settings,
) -> Dict[str, Any]:
    """Send an approval email via Apps Script webhook (preferred if configured) or SMTP."""
    to_email = str(registration.get("userEmail") or "").strip()
    if not is_valid_email(to_email):
        return {"ok": False, "skipped": True, "reason": "missing_or_invalid_email"}
    if not cfg.mail_enabled:
        return {"ok": False, "skipped": True, "reason": "mail_unconfigured"}

    if cfg.mail_webhook_enabled:
        subject, text_body, html_body = build_approval_email_content(registration, tournament=tournament)
        return _send_via_mail_webhook(to_email, subject, text_body, html_body, cfg)

    sender = cfg.smtp_from or cfg.smtp_user
    if "<" not in sender:
        sender = f"Unite Esports Community <{sender}>"

    msg = build_approval_email(registration, tournament=tournament, from_addr=sender)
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
        logger.warning("Failed to send approval email via SMTP to %s: %s", to_email, exc)
        return {"ok": False, "provider": "smtp", "skipped": False, "error": str(exc)}


async def send_approval_email(
    registration: Dict[str, Any],
    tournament: Optional[Dict[str, Any]],
    cfg: Settings,
) -> Dict[str, Any]:
    """Send an approval email off the async event loop."""
    return await anyio.to_thread.run_sync(send_approval_email_sync, registration, tournament, cfg)
