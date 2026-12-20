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


def _format_structured_text_email(
    header: str,
    intro: str,
    fields: list,
    footer_note: str,
) -> str:
    lines = [
        "UNITE ESPORTS COMMUNITY (UEC)",
        header,
        "----------------------------------------",
        "",
        intro,
        "",
    ]
    for label, value in fields:
        lines.append(f"{label:<16}: {value}")
    lines.extend(
        [
            "",
            "----------------------------------------",
            footer_note,
            "Dashboard : https://uec.pages.dev/tournaments.html",
            "",
            "UEC · PLAY. COMPETE. UNITE.",
        ]
    )
    return "\n".join(lines)


def build_approval_email_content(
    registration: Dict[str, Any],
    tournament: Optional[Dict[str, Any]] = None,
) -> Tuple[str, str]:
    """Build (subject, text_body) for a plain structured text approval email."""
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

    fields = [
        ("Tournament", f"{t_title} ({t_game})"),
        ("Schedule", t_schedule),
        ("Team Name", team_name),
        ("Captain IGN", captain_ign),
        ("In-Game UID", in_game_id),
    ]
    if squad_players:
        fields.append(("Roster", squad_players))
    if t_prize:
        fields.append(("Prize Pool", t_prize))
    if pass_code:
        fields.append(("Pass Code", pass_code))
    fields.append(("Payment", f"{payment_status}" + (f" ({payment_ref})" if payment_ref else "")))

    text_body = _format_structured_text_email(
        header="SQUAD SLOT APPROVED",
        intro=f"Hello {captain_ign},\nYour squad registration for {t_title} ({t_game}) has been APPROVED.",
        fields=fields,
        footer_note="View your E-Ticket Pass and room credentials (once released) on your dashboard.",
    )
    return subject, text_body


def build_room_credentials_email_content(
    registration: Dict[str, Any],
    tournament: Optional[Dict[str, Any]],
    room_id: str,
    room_password: str,
) -> Tuple[str, str]:
    """Build (subject, text_body) for a plain structured text Room ID & Password email."""
    team_name = str(registration.get("teamName") or "Squad").strip()
    captain_ign = str(registration.get("captainIgn") or registration.get("userName") or "Captain").strip()
    t_title = str((tournament or {}).get("title") or registration.get("tournamentTitle") or "UEC Tournament").strip()
    t_game = str((tournament or {}).get("game") or registration.get("game") or "Esports").strip()
    t_schedule = str((tournament or {}).get("schedule") or "TBA").strip()

    subject = f"[UEC] Room ID & Password: {t_title} — {team_name}"
    fields = [
        ("Room ID", room_id),
        ("Password", room_password),
        ("Tournament", f"{t_title} ({t_game})"),
        ("Team Name", team_name),
        ("Captain IGN", captain_ign),
        ("Schedule", t_schedule),
    ]
    text_body = _format_structured_text_email(
        header="ROOM CREDENTIALS RELEASED",
        intro=f"Hello {captain_ign},\nMatch lobby credentials for {t_title} are now live for squad {team_name}.",
        fields=fields,
        footer_note="Join before match start. Keep these credentials strictly within your registered squad.",
    )
    return subject, text_body


def room_mail_key(reg_id: str, room_id: str, room_password: str) -> str:
    return f"{reg_id}:{room_id}:{room_password}"


def build_newsletter_tournament_email_content(tournament: Dict[str, Any]) -> Tuple[str, str]:
    """Build (subject, text_body) for a new tournament newsletter alert."""
    t_title = str(tournament.get("title") or "UEC Tournament").strip()
    t_game = str(tournament.get("game") or "Esports").strip()
    t_status = str(tournament.get("status") or "Open").strip()
    t_schedule = str(tournament.get("schedule") or "TBA").strip()
    t_fee = str(tournament.get("entryFee") or "Free").strip() or "Free"
    t_prize = str(tournament.get("prize") or "").strip()
    max_slots = int(tournament.get("maxSlots", 0) or 0)

    subject = f"[UEC] New Tournament: {t_title} ({t_game})"
    fields = [
        ("Tournament", t_title),
        ("Game", t_game),
        ("Status", t_status),
        ("Schedule", t_schedule),
        ("Entry Fee", t_fee),
    ]
    if t_prize:
        fields.append(("Prize Pool", t_prize))
    if max_slots > 0:
        fields.append(("Max Slots", f"{max_slots} Squads"))

    text_body = _format_structured_text_email(
        header="NEW TOURNAMENT ALERT",
        intro=f"Hello UEC Member,\nA new tournament ({t_title}) is now {t_status.lower()} for registrations on Unite Esports Community.",
        fields=fields,
        footer_note="Register your squad at https://uec.pages.dev/tournaments.html before slots fill up.",
    )
    return subject, text_body


def build_newsletter_blog_email_content(post: Dict[str, Any]) -> Tuple[str, str]:
    """Build (subject, text_body) for a new blog / announcement alert."""
    p_title = str(post.get("title") or "UEC Announcement").strip()
    p_category = str(post.get("category") or "Community").strip()
    p_summary = str(post.get("summary") or "").strip()

    subject = f"[UEC] {p_category}: {p_title}"
    fields = [
        ("Title", p_title),
        ("Category", p_category),
        ("Details", "https://uec.pages.dev/blog.html"),
    ]
    intro = f"Hello UEC Member,\n{p_summary}" if p_summary else f"Hello UEC Member,\nNew update posted on UEC: {p_title}"
    text_body = _format_structured_text_email(
        header="COMMUNITY ANNOUNCEMENT",
        intro=intro,
        fields=fields,
        footer_note="Read all community announcements and scrim updates at https://uec.pages.dev/blog.html.",
    )
    return subject, text_body


def build_newsletter_custom_email_content(
    subject_text: str,
    message_text: str,
    link_url: str = "",
) -> Tuple[str, str]:
    """Build (subject, text_body) for a manual newsletter broadcast alert."""
    clean_subj = str(subject_text or "Community Update").strip()[:120]
    subject = clean_subj if clean_subj.upper().startswith("[UEC]") else f"[UEC] {clean_subj}"
    clean_msg = str(message_text or "").strip()[:1200]
    clean_link = str(link_url or "").strip()[:400]

    fields = [("Source", "Unite Esports Community")]
    if clean_link:
        fields.append(("Link", clean_link))

    text_body = _format_structured_text_email(
        header="UEC COMMUNITY ALERT",
        intro=clean_msg,
        fields=fields,
        footer_note="Visit https://uec.pages.dev for live schedules, tournaments, and community chat.",
    )
    return subject, text_body


def _build_email_message(
    to_email: str,
    subject: str,
    text_body: str,
    from_addr: str,
) -> EmailMessage:
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = from_addr
    msg["To"] = to_email
    msg.set_content(text_body)
    return msg


def build_approval_email(
    registration: Dict[str, Any],
    tournament: Optional[Dict[str, Any]] = None,
    from_addr: str = "uniteesportscommunity@gmail.com",
) -> EmailMessage:
    """Build a plain structured text EmailMessage for SMTP delivery."""
    to_email = str(registration.get("userEmail") or "").strip()
    subject, text_body = build_approval_email_content(registration, tournament=tournament)
    return _build_email_message(to_email, subject, text_body, from_addr)


def _send_via_mail_webhook(
    to_email: str,
    subject: str,
    text_body: str,
    cfg: Settings,
) -> Dict[str, Any]:
    payload: Dict[str, Any] = {
        "to": to_email,
        "subject": subject,
        "textBody": text_body,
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
        logger.warning("Failed to send email via webhook to %s: %s", to_email, exc)
        return {"ok": False, "provider": "webhook", "skipped": False, "error": str(exc)}


def _deliver_email_sync(
    to_email: str,
    subject: str,
    text_body: str,
    cfg: Settings,
) -> Dict[str, Any]:
    if not is_valid_email(to_email):
        return {"ok": False, "skipped": True, "reason": "missing_or_invalid_email"}
    if not cfg.mail_enabled:
        return {"ok": False, "skipped": True, "reason": "mail_unconfigured"}

    if cfg.mail_webhook_enabled:
        return _send_via_mail_webhook(to_email, subject, text_body, cfg)

    sender = cfg.smtp_from or cfg.smtp_user
    if "<" not in sender:
        sender = f"Unite Esports Community <{sender}>"

    msg = _build_email_message(to_email, subject, text_body, from_addr=sender)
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
    """Send a plain structured text approval email via webhook or SMTP."""
    to_email = str(registration.get("userEmail") or "").strip()
    subject, text_body = build_approval_email_content(registration, tournament=tournament)
    return _deliver_email_sync(to_email, subject, text_body, cfg)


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
    """Send a plain structured text Room ID & Password email via webhook or SMTP."""
    to_email = str(registration.get("userEmail") or "").strip()
    subject, text_body = build_room_credentials_email_content(
        registration, tournament, room_id, room_password
    )
    return _deliver_email_sync(to_email, subject, text_body, cfg)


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


def send_newsletter_alert_email_sync(
    to_email: str,
    subject: str,
    text_body: str,
    cfg: Settings,
) -> Dict[str, Any]:
    """Send a plain structured text newsletter alert email via webhook or SMTP."""
    return _deliver_email_sync(str(to_email or "").strip(), subject, text_body, cfg)


async def send_newsletter_alert_email(
    to_email: str,
    subject: str,
    text_body: str,
    cfg: Settings,
) -> Dict[str, Any]:
    """Send a newsletter alert email off the async event loop."""
    return await anyio.to_thread.run_sync(
        send_newsletter_alert_email_sync, to_email, subject, text_body, cfg
    )
