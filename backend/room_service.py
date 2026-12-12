import base64
import hashlib
import logging
import re
from typing import Any, Dict, Optional

import httpx
from cryptography.fernet import Fernet, InvalidToken

from .config import Settings

logger = logging.getLogger("uec.room")


def _build_fernet(cfg: Settings) -> Fernet:
    seed = cfg.room_encryption_key or f"uec-room-cred-v1:{cfg.session_secret}"
    digest = hashlib.sha256(seed.encode("utf-8")).digest()
    key = base64.urlsafe_b64encode(digest)
    return Fernet(key)


def encrypt_room_secret(plaintext: str, cfg: Settings) -> str:
    cleaned = (plaintext or "").strip()
    if not cleaned:
        return ""
    return _build_fernet(cfg).encrypt(cleaned.encode("utf-8")).decode("ascii")


def decrypt_room_secret(ciphertext: str, cfg: Settings) -> str:
    cleaned = (ciphertext or "").strip()
    if not cleaned:
        return ""
    try:
        return _build_fernet(cfg).decrypt(cleaned.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError, Exception):
        logger.warning("Failed to decrypt room credential; encryption key may have changed.")
        return ""


def normalize_whatsapp_number(raw: str, default_country_code: str = "91") -> str:
    digits = re.sub(r"\D+", "", raw or "")
    if not digits:
        return ""
    if digits.startswith("00"):
        digits = digits[2:]
    if len(digits) == 11 and digits.startswith("0"):
        digits = f"{default_country_code}{digits[1:]}"
    elif len(digits) == 10 and default_country_code:
        digits = f"{default_country_code}{digits}"
    if len(digits) < 10 or len(digits) > 15:
        return ""
    return digits


def format_room_whatsapp_text(
    tournament: Dict[str, Any],
    registration: Dict[str, Any],
    room_id: str,
    room_password: str,
) -> str:
    title = str(tournament.get("title") or "UEC Tournament")
    game = str(tournament.get("game") or "UEC")
    schedule = str(tournament.get("schedule") or "TBA")
    team_name = str(registration.get("teamName") or registration.get("captainIgn") or "Squad")
    return (
        f"UEC Room Credentials - {title} ({game})\n"
        f"Squad: {team_name}\n"
        f"Schedule: {schedule}\n"
        f"Room ID: {room_id}\n"
        f"Password: {room_password}\n\n"
        f"Please join before match start. View pass at https://uec.pages.dev/tournaments.html"
    )


async def _send_via_meta_cloud(
    to_digits: str,
    tournament: Dict[str, Any],
    registration: Dict[str, Any],
    room_id: str,
    room_password: str,
    message_text: str,
    cfg: Settings,
    client: httpx.AsyncClient,
) -> Dict[str, Any]:
    url = f"https://graph.facebook.com/v21.0/{cfg.whatsapp_phone_number_id}/messages"
    headers = {
        "Authorization": f"Bearer {cfg.whatsapp_access_token}",
        "Content-Type": "application/json",
    }
    if cfg.whatsapp_template_name:
        payload: Dict[str, Any] = {
            "messaging_product": "whatsapp",
            "to": to_digits,
            "type": "template",
            "template": {
                "name": cfg.whatsapp_template_name,
                "language": {"code": cfg.whatsapp_template_lang},
                "components": [
                    {
                        "type": "body",
                        "parameters": [
                            {"type": "text", "text": str(tournament.get("title") or "UEC Tournament")},
                            {"type": "text", "text": str(registration.get("teamName") or "Squad")},
                            {"type": "text", "text": room_id},
                            {"type": "text", "text": room_password},
                            {"type": "text", "text": str(tournament.get("schedule") or "TBA")},
                        ],
                    }
                ],
            },
        }
    else:
        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to_digits,
            "type": "text",
            "text": {"preview_url": False, "body": message_text},
        }

    resp = await client.post(url, json=payload, headers=headers)
    if resp.status_code >= 400:
        return {
            "ok": False,
            "provider": "meta",
            "statusCode": resp.status_code,
            "error": resp.text[:240],
        }
    return {"ok": True, "provider": "meta", "statusCode": resp.status_code}


async def _send_via_webhook(
    to_digits: str,
    tournament: Dict[str, Any],
    registration: Dict[str, Any],
    room_id: str,
    room_password: str,
    message_text: str,
    cfg: Settings,
    client: httpx.AsyncClient,
) -> Dict[str, Any]:
    headers = {"Content-Type": "application/json"}
    if cfg.whatsapp_webhook_secret:
        headers["X-UEC-Webhook-Secret"] = cfg.whatsapp_webhook_secret
    payload = {
        "event": "room_credentials",
        "to": to_digits,
        "tournamentId": str(tournament.get("id") or ""),
        "tournamentTitle": str(tournament.get("title") or ""),
        "game": str(tournament.get("game") or ""),
        "schedule": str(tournament.get("schedule") or ""),
        "registrationId": str(registration.get("id") or ""),
        "teamName": str(registration.get("teamName") or ""),
        "captainIgn": str(registration.get("captainIgn") or ""),
        "roomId": room_id,
        "roomPassword": room_password,
        "message": message_text,
    }
    resp = await client.post(cfg.whatsapp_webhook_url, json=payload, headers=headers)
    if resp.status_code >= 400:
        return {
            "ok": False,
            "provider": "webhook",
            "statusCode": resp.status_code,
            "error": resp.text[:240],
        }
    return {"ok": True, "provider": "webhook", "statusCode": resp.status_code}


async def send_whatsapp_room_message(
    to_phone: str,
    tournament: Dict[str, Any],
    registration: Dict[str, Any],
    room_id: str,
    room_password: str,
    cfg: Settings,
    http_client: Optional[httpx.AsyncClient] = None,
) -> Dict[str, Any]:
    to_digits = normalize_whatsapp_number(to_phone, cfg.whatsapp_default_country_code)
    if not to_digits:
        return {"ok": False, "provider": "none", "error": "Invalid or missing WhatsApp number."}

    if not cfg.whatsapp_enabled:
        logger.info(
            "WhatsApp dispatch skipped (unconfigured) for tournament=%s reg=%s to=%s",
            tournament.get("id"),
            registration.get("id"),
            to_digits,
        )
        return {
            "ok": False,
            "provider": "unconfigured",
            "error": "WhatsApp API is not configured yet.",
        }

    message_text = format_room_whatsapp_text(tournament, registration, room_id, room_password)

    async def _attempt(client: httpx.AsyncClient) -> Dict[str, Any]:
        if cfg.whatsapp_meta_enabled:
            res = await _send_via_meta_cloud(
                to_digits, tournament, registration, room_id, room_password, message_text, cfg, client
            )
            if res["ok"] or not cfg.whatsapp_webhook_url:
                return res
            logger.warning("Meta WhatsApp send failed (%s); falling back to webhook.", res.get("error"))
        return await _send_via_webhook(
            to_digits, tournament, registration, room_id, room_password, message_text, cfg, client
        )

    try:
        if http_client is not None:
            return await _attempt(http_client)
        async with httpx.AsyncClient(timeout=12.0) as owned_client:
            return await _attempt(owned_client)
    except Exception as exc:
        logger.warning("WhatsApp dispatch error for reg=%s: %s", registration.get("id"), exc)
        return {"ok": False, "provider": "error", "error": str(exc)[:200]}
