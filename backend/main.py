import asyncio
import hashlib
import hmac
import logging
import re
import time
from contextlib import asynccontextmanager
from typing import Any, Dict, List, Optional, Tuple, Union

import anyio
import httpx
import razorpay
from fastapi import FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .auth import (
    create_session_token,
    get_current_user,
    get_firebase_app,
    require_admin,
    verify_firebase_id_token,
)
from .config import Settings, settings as default_settings
from .db import (
    DuplicateRegistrationError,
    SlotFullError,
    SQLiteStore,
    TournamentClosedError,
    TournamentNotFoundError,
)
from .firestore_store import FirestoreStore
from .mail_service import (
    DEFAULT_ROOM_SENT_LOG_PATH,
    DEFAULT_SENT_LOG_PATH,
    build_newsletter_blog_email_content,
    build_newsletter_custom_email_content,
    build_newsletter_tournament_email_content,
    is_valid_email,
    load_sent_log,
    mark_sent_in_log,
    room_mail_key,
    save_sent_log,
    send_approval_email,
    send_newsletter_alert_email,
    send_room_credentials_email,
)
from .room_service import (
    decrypt_room_secret,
    encrypt_room_secret,
    send_whatsapp_room_message,
)
from .sheets_service import (
    build_approved_xlsx_bytes,
    get_service_account_email,
    normalize_google_sheet_url,
    sync_tournament_to_google_sheet,
)

logger = logging.getLogger("uec.backend")

StoreType = Union[FirestoreStore, SQLiteStore]


def create_store(cfg: Settings) -> StoreType:
    mode = cfg.db_backend
    has_creds = bool(cfg.firebase_service_account_json or cfg.firebase_service_account_path.is_file())

    if mode == "firestore":
        store = FirestoreStore(get_firebase_app(cfg))
        store.init()
        return store

    if mode == "auto" and has_creds:
        try:
            store = FirestoreStore(get_firebase_app(cfg))
            store.init()
            logger.info("Connected to Cloud Firestore (project: %s).", cfg.firebase_project_id)
            return store
        except Exception as exc:
            logger.warning(
                "Firestore not ready yet (%s). Using SQLite fallback at %s until Firestore API/database is enabled.",
                exc,
                cfg.db_path,
            )

    sqlite_store = SQLiteStore(cfg.db_path)
    sqlite_store.init()
    return sqlite_store


class FirebaseAuthRequest(BaseModel):
    id_token: str


class ChatMessageRequest(BaseModel):
    text: str


class BanMemberRequest(BaseModel):
    banned: bool


class SocialLinkPayload(BaseModel):
    id: str
    platform: str = "discord"
    label: str = ""
    description: str = ""
    url: str = "#"
    enabled: bool = True


class VideoHighlightPayload(BaseModel):
    id: str
    title: str = "UEC Highlight"
    url: str = ""
    enabled: bool = True


class BroadcastStreamPayload(BaseModel):
    id: str
    label: str = "Main Stream"
    url: str = ""
    enabled: bool = True


class BroadcastSchedulePayload(BaseModel):
    id: str
    matchLabel: str = ""
    game: str = "BGMI"
    timeLabel: str = ""
    casters: str = ""
    status: str = "Upcoming"
    vodUrl: str = ""


class BroadcastArchivePayload(BaseModel):
    id: str
    title: str = ""
    game: str = "BGMI"
    winnerTeam: str = ""
    totalPts: int = 0
    kills: int = 0
    vodUrl: str = ""
    dateLabel: str = ""


class NewsletterSubscribeRequest(BaseModel):
    email: str
    source: str = ""


class NewsletterBroadcastRequest(BaseModel):
    subject: str
    message: str
    linkUrl: str = ""


class SiteSettingsUpdateRequest(BaseModel):
    heroTagline: Optional[str] = None
    heroTitle: Optional[str] = None
    heroSubtitle: Optional[str] = None
    heroDescription: Optional[str] = None
    aboutTitle: Optional[str] = None
    aboutDescription: Optional[str] = None
    tournamentsTitle: Optional[str] = None
    tournamentsSubtitle: Optional[str] = None
    tournamentsStatus: Optional[str] = None
    contactEmail: Optional[str] = None
    legalEntityName: Optional[str] = None
    supportPhone: Optional[str] = None
    businessAddress: Optional[str] = None
    discordUrl: Optional[str] = None
    instagramUrl: Optional[str] = None
    youtubeUrl: Optional[str] = None
    chatEnabled: Optional[bool] = None
    announcement: Optional[str] = None
    announcementPopupEnabled: Optional[bool] = None
    announcementPopupTitle: Optional[str] = None
    announcementPopupMessage: Optional[str] = None
    announcementPopupImageUrl: Optional[str] = None
    announcementPopupButtonText: Optional[str] = None
    announcementPopupButtonUrl: Optional[str] = None
    discordServerId: Optional[str] = None
    socialLinks: Optional[List[SocialLinkPayload]] = None
    videoHighlights: Optional[List[VideoHighlightPayload]] = None
    broadcastLiveEnabled: Optional[bool] = None
    broadcastOverlayKey: Optional[str] = None
    broadcastStreams: Optional[List[BroadcastStreamPayload]] = None
    broadcastSchedule: Optional[List[BroadcastSchedulePayload]] = None
    broadcastArchives: Optional[List[BroadcastArchivePayload]] = None
    upiScannerEnabled: Optional[bool] = None
    upiId: Optional[str] = None
    upiPayeeName: Optional[str] = None
    newsletterAutoAlert: Optional[bool] = None
    googleSheetUrl: Optional[str] = None
    googleSheetAutoSync: Optional[bool] = None
    googleSheetWebhookUrl: Optional[str] = None
    googleSheetTournamentUrls: Optional[Dict[str, str]] = None


class SheetSyncRequest(BaseModel):
    tournamentId: str = ""


class TournamentSheetUrlRequest(BaseModel):
    sheetUrl: str = ""


class TournamentCreateRequest(BaseModel):
    title: str
    game: str
    schedule: str = ""
    status: str = "Upcoming"
    prize: str = ""
    registerUrl: str = ""
    entryFee: str = ""
    qrCodeUrl: str = ""
    maxSlots: int = 0


class TournamentStatusRequest(BaseModel):
    status: str


class TournamentRoomRequest(BaseModel):
    roomId: str
    roomPassword: str
    releaseAt: int = 0
    releaseNow: bool = False


class CreateOrderRequest(BaseModel):
    amount: int
    currency: str = "INR"
    receipt: str = ""


class VerifyPaymentRequest(BaseModel):
    razorpay_order_id: str = ""
    razorpay_payment_id: str = ""
    razorpay_signature: str = ""


class TournamentRegisterRequest(BaseModel):
    teamName: str
    captainIgn: str
    inGameId: str
    squadPlayers: str = ""
    contact: str = ""
    paymentRef: str = ""
    razorpayOrderId: str = ""
    razorpayPaymentId: str = ""
    razorpaySignature: str = ""


class RegistrationStatusRequest(BaseModel):
    status: str


class SendApprovalMailsRequest(BaseModel):
    tournamentId: str = ""
    resend: bool = False


class SendRoomMailsRequest(BaseModel):
    resend: bool = False


class OverlayRowPayload(BaseModel):
    teamName: str
    kills: int = 0
    placePts: int = 0
    totalPts: Optional[int] = None
    alive: int = 4


class OverlayLinkPayload(BaseModel):
    id: str
    label: str = "Custom Overlay"
    scene: str = "auto"
    theme: str = ""
    enabled: bool = True


class OverlayUpdateRequest(BaseModel):
    title: str = "ESPORTS CUP"
    subtitle: str = "STANDINGS"
    matchLabel: str = "LIVE MATCH"
    game: str = "BGMI"
    scene: str = "standings"
    theme: str = "transparent"
    visible: bool = False
    ticker: str = "UNITE ESPORTS COMMUNITY · WWW.UEC.PAGES.DEV"
    countdownSeconds: int = 0
    countdownEndsAt: int = 0
    sceneToggles: Dict[str, bool] = {}
    customLinks: List[OverlayLinkPayload] = []
    lowerThirdTitle: str = ""
    lowerThirdText: str = ""
    lowerThirdDurationSec: int = 0
    lowerThirdExpiresAt: int = 0
    rows: List[OverlayRowPayload] = []


class BlogPostCreateRequest(BaseModel):
    title: str
    category: str = "Community"
    summary: str
    imageUrl: str = ""


class TeamMemberCreateRequest(BaseModel):
    name: str
    role: str
    division: str = ""
    bio: str = ""
    icon: str = "fas fa-gamepad"
    photoUrl: str = ""
    linkUrl: str = ""


def parse_entry_fee_paise(entry_fee: str) -> int:
    """Convert an entry-fee label such as '₹50 / Squad' into INR paise (0 when free/unset)."""
    raw = (entry_fee or "").strip()
    if not raw or re.search(r"\bfree\b", raw, re.IGNORECASE):
        return 0
    match = re.search(r"(\d+(?:\.\d{1,2})?)", raw.replace(",", ""))
    if not match:
        return 0
    rupees = float(match.group(1))
    return max(0, int(round(rupees * 100)))


def _get_razorpay_client(cfg: Settings) -> razorpay.Client:
    if not cfg.razorpay_enabled:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Razorpay API credentials are not configured.",
        )
    return razorpay.Client(auth=(cfg.razorpay_key_id, cfg.razorpay_key_secret))


async def create_razorpay_order(
    amount_paise: int,
    receipt: str,
    notes: Dict[str, str],
    cfg: Settings,
    currency: str = "INR",
) -> Dict[str, Any]:
    client = _get_razorpay_client(cfg)
    order_payload: Dict[str, Any] = {
        "amount": amount_paise,
        "currency": (currency or "INR").strip().upper()[:10] or "INR",
        "receipt": receipt[:40],
        "notes": notes,
    }
    try:
        return await anyio.to_thread.run_sync(client.order.create, order_payload)
    except razorpay.errors.BadRequestError as exc:
        logger.warning("Razorpay order auth/request failed: %s", exc)
        msg = str(exc)
        code = status.HTTP_401_UNAUTHORIZED if "auth" in msg.lower() else status.HTTP_400_BAD_REQUEST
        raise HTTPException(status_code=code, detail=msg or "Invalid Razorpay request.")
    except Exception as exc:
        logger.error("Razorpay order creation error: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Payment gateway failed to create order.",
        )


async def fetch_razorpay_order(order_id: str, cfg: Settings) -> Dict[str, Any]:
    client = _get_razorpay_client(cfg)
    try:
        return await anyio.to_thread.run_sync(client.order.fetch, order_id)
    except razorpay.errors.BadRequestError as exc:
        logger.warning("Razorpay order lookup failed: %s", exc)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Could not verify Razorpay order.")
    except Exception as exc:
        logger.error("Razorpay order lookup error: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Payment gateway order lookup failed.",
        )


def verify_razorpay_signature(order_id: str, payment_id: str, signature: str, key_secret: str) -> bool:
    expected_sig = hmac.new(
        key_secret.encode("utf-8"),
        f"{order_id}|{payment_id}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected_sig, signature)


async def verify_razorpay_payment(
    order_id: str,
    payment_id: str,
    signature: str,
    expected_amount_paise: int,
    tournament_id: str,
    uid: str,
    cfg: Settings,
) -> None:
    if not verify_razorpay_signature(order_id, payment_id, signature, cfg.razorpay_key_secret):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid Razorpay payment signature.",
        )
    order = await fetch_razorpay_order(order_id, cfg)
    notes = order.get("notes") or {}
    if (
        int(order.get("amount") or 0) != expected_amount_paise
        or str(notes.get("tournamentId", "")) != str(tournament_id)
        or str(notes.get("uid", "")) != uid
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Razorpay order details do not match this registration.",
        )


def _raise_slot_http_error(exc: Exception) -> None:
    if isinstance(exc, TournamentNotFoundError):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    if isinstance(exc, TournamentClosedError):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    if isinstance(exc, (DuplicateRegistrationError, SlotFullError)):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    raise exc


def _validate_registration_eligibility(
    store: StoreType, tournament_id: str, user: Optional[Dict[str, Any]]
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sign in with Google to register for tournaments.",
        )
    if store.is_member_banned(user["uid"]):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your account is banned from tournament participation.",
        )
    tournament = store.get_tournament(tournament_id)
    if not tournament:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tournament not found.")
    if (tournament.get("status") or "").strip().lower() != "open":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Registration is closed (current status: {tournament.get('status', 'Upcoming')}).",
        )
    if store.get_user_registration(tournament_id, user["uid"]):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="You have already registered for this tournament.",
        )
    max_slots = int(tournament.get("maxSlots") or 0)
    if max_slots > 0 and int(tournament.get("registrationCount") or 0) >= max_slots:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This tournament is full. All slots have been claimed.",
        )
    return user, tournament


def _clean_registration_fields(body: TournamentRegisterRequest) -> Dict[str, str]:
    fields = {
        "team_name": body.teamName.strip()[:60],
        "captain_ign": body.captainIgn.strip()[:50],
        "in_game_id": body.inGameId.strip()[:50],
        "squad_players": body.squadPlayers.strip()[:240],
        "contact": body.contact.strip()[:80],
        "payment_ref": body.paymentRef.strip()[:80],
    }
    if not fields["team_name"] or not fields["captain_ign"] or not fields["in_game_id"] or not fields["contact"]:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Team name, captain IGN, in-game ID, and WhatsApp number are required.",
        )
    return fields


class ChatConnectionManager:
    def __init__(self) -> None:
        self.active: List[WebSocket] = []

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self.active.append(websocket)

    def disconnect(self, websocket: WebSocket) -> None:
        if websocket in self.active:
            self.active.remove(websocket)

    async def broadcast(self, payload: dict) -> None:
        stale: List[WebSocket] = []
        for ws in list(self.active):
            try:
                await ws.send_json(payload)
            except Exception:
                stale.append(ws)
        for ws in stale:
            self.disconnect(ws)


def create_app(app_settings: Optional[Settings] = None) -> FastAPI:
    cfg = app_settings or default_settings
    manager = ChatConnectionManager()
    overlay_manager = ChatConnectionManager()
    state: Dict[str, Optional[StoreType]] = {"store": None}
    site_data_cache: Dict[str, Any] = {"payload": None, "expires_at": 0.0}
    SITE_DATA_CACHE_TTL_SECONDS = 20.0
    dispatch_lock = asyncio.Lock()

    def invalidate_site_data_cache() -> None:
        site_data_cache["payload"] = None
        site_data_cache["expires_at"] = 0.0

    def get_store() -> StoreType:
        if state["store"] is None:
            state["store"] = create_store(cfg)
        return state["store"]

    async def _send_room_mail_for_reg(
        reg: Dict[str, Any],
        tournament_row: Dict[str, Any],
        room_id: str,
        room_pw: str,
        room_log: Dict[str, Any],
        force: bool = False,
    ) -> Tuple[bool, str]:
        if not cfg.mail_enabled or reg.get("status") != "Approved":
            return False, "skipped"
        reg_id = str(reg.get("id") or "")
        to_email = str(reg.get("userEmail") or "").strip()
        if not reg_id or not is_valid_email(to_email):
            return False, "no_email"
        k = room_mail_key(reg_id, room_id, room_pw)
        if not force and k in room_log:
            return False, "already_sent"
        try:
            res = await send_room_credentials_email(reg, tournament_row, room_id, room_pw, cfg)
            if res.get("ok"):
                room_log[k] = {
                    "registrationId": reg_id,
                    "email": to_email,
                    "teamName": str(reg.get("teamName") or "").strip(),
                    "tournamentId": str(tournament_row.get("id") or "").strip(),
                    "sentAt": int(time.time() * 1000),
                }
                save_sent_log(room_log, DEFAULT_ROOM_SENT_LOG_PATH)
                return True, "sent"
            return False, str(res.get("error") or res.get("reason") or "failed")
        except Exception as exc:
            logger.warning("Room mail failed for %s: %s", reg_id, exc)
            return False, str(exc)

    async def _dispatch_room_for_tournament(
        store: StoreType, secret_row: Dict[str, Any], force_all: bool = False
    ) -> Dict[str, Any]:
        room_id = decrypt_room_secret(secret_row.get("roomIdEnc", ""), cfg)
        room_pw = decrypt_room_secret(secret_row.get("roomPasswordEnc", ""), cfg)
        if not (room_id and room_pw):
            return {
                "sent": 0,
                "failed": 0,
                "skipped": 0,
                "unconfigured": not cfg.whatsapp_enabled,
                "mailSent": 0,
                "mailFailed": 0,
                "mailUnconfigured": not cfg.mail_enabled,
            }

        regs = store.list_registrations_for_room_dispatch(
            secret_row["id"], only_unnotified=not force_all
        )
        now_ms = int(time.time() * 1000)
        store.mark_tournament_room_released(secret_row["id"], now_ms)
        if not regs and not cfg.mail_enabled:
            return {
                "sent": 0,
                "failed": 0,
                "skipped": 0,
                "unconfigured": not cfg.whatsapp_enabled,
                "mailSent": 0,
                "mailFailed": 0,
                "mailUnconfigured": True,
            }

        sent = 0
        failed = 0
        skipped = 0
        async with httpx.AsyncClient(timeout=12.0) as client:
            for reg in regs:
                res = await send_whatsapp_room_message(
                    reg.get("contact", ""), secret_row, reg, room_id, room_pw, cfg, http_client=client
                )
                msg_now = int(time.time() * 1000)
                if res.get("ok"):
                    store.mark_registration_room_notification(reg["id"], msg_now, "")
                    sent += 1
                elif res.get("provider") == "unconfigured":
                    store.mark_registration_room_notification(reg["id"], 0, res.get("error", ""))
                    skipped += 1
                else:
                    store.mark_registration_room_notification(reg["id"], 0, res.get("error", "Send failed"))
                    failed += 1

        mail_sent = 0
        mail_failed = 0
        if cfg.mail_enabled:
            mail_regs = regs if force_all else store.list_registrations_for_room_dispatch(
                secret_row["id"], only_unnotified=False
            )
            room_log = load_sent_log(DEFAULT_ROOM_SENT_LOG_PATH)
            for reg in mail_regs:
                ok_mail, status_mail = await _send_room_mail_for_reg(
                    reg, secret_row, room_id, room_pw, room_log, force=force_all
                )
                if ok_mail:
                    mail_sent += 1
                elif status_mail not in ("skipped", "no_email", "already_sent"):
                    mail_failed += 1

        return {
            "sent": sent,
            "failed": failed,
            "skipped": skipped,
            "unconfigured": not cfg.whatsapp_enabled,
            "mailSent": mail_sent,
            "mailFailed": mail_failed,
            "mailUnconfigured": not cfg.mail_enabled,
        }

    async def _dispatch_single_registration_if_released(
        store: StoreType, reg: Dict[str, Any]
    ) -> Dict[str, Any]:
        if reg.get("status") != "Approved":
            return reg
        secret = store.get_tournament_room_secret(str(reg.get("tournamentId", "")))
        if not secret:
            return reg
        now_ms = int(time.time() * 1000)
        rel_at = int(secret.get("roomReleaseAt", 0) or 0)
        if not (secret.get("roomIdEnc") and secret.get("roomPasswordEnc") and 0 < rel_at <= now_ms):
            return reg
        room_id = decrypt_room_secret(secret["roomIdEnc"], cfg)
        room_pw = decrypt_room_secret(secret["roomPasswordEnc"], cfg)
        if not (room_id and room_pw):
            return reg

        if int(reg.get("roomNotifiedAt", 0) or 0) == 0:
            res = await send_whatsapp_room_message(
                reg.get("contact", ""), secret, reg, room_id, room_pw, cfg
            )
            msg_now = int(time.time() * 1000)
            if res.get("ok"):
                store.mark_registration_room_notification(reg["id"], msg_now, "")
                reg = {**reg, "roomNotifiedAt": msg_now, "roomNotifyError": ""}
            else:
                err_txt = str(res.get("error", "") or "")
                store.mark_registration_room_notification(reg["id"], 0, err_txt)
                reg = {**reg, "roomNotifyError": err_txt}

        if cfg.mail_enabled:
            room_log = load_sent_log(DEFAULT_ROOM_SENT_LOG_PATH)
            await _send_room_mail_for_reg(reg, secret, room_id, room_pw, room_log, force=False)

        return {
            **reg,
            "roomCredentials": {
                "roomId": room_id,
                "roomPassword": room_pw,
                "releasedAt": int(secret.get("roomReleasedAt") or rel_at),
            },
        }

    async def _send_approval_mail_safe(
        store: StoreType, reg: Dict[str, Any], tournament: Optional[Dict[str, Any]] = None
    ) -> bool:
        if not cfg.mail_enabled or reg.get("status") != "Approved":
            return False
        reg_id = str(reg.get("id") or "")
        if not reg_id:
            return False
        sent_log = load_sent_log(DEFAULT_SENT_LOG_PATH)
        if reg_id in sent_log:
            return False
        try:
            t_info = tournament
            if t_info is None:
                tid = str(reg.get("tournamentId") or "")
                t_info = next((t for t in store.list_tournaments() if str(t.get("id")) == tid), None)
            res = await send_approval_email(reg, t_info, cfg)
            if res.get("ok"):
                mark_sent_in_log(reg, path=DEFAULT_SENT_LOG_PATH, sent_map=sent_log)
                return True
        except Exception as exc:
            logger.warning("Approval email hook failed for %s: %s", reg_id, exc)
        return False

    async def _broadcast_newsletter_alert(
        store: StoreType,
        subject: str,
        text_body: str,
    ) -> Dict[str, Any]:
        if not cfg.mail_enabled:
            return {"ok": False, "total": 0, "sent": 0, "failed": 0, "unconfigured": True, "lastError": ""}
        subscribers = store.list_newsletter_subscribers(limit=500)
        seen: set = set()
        sent = 0
        failed = 0
        last_error = ""
        for sub in subscribers:
            to_email = str(sub.get("email") or "").strip().lower()
            if not is_valid_email(to_email) or to_email in seen:
                continue
            seen.add(to_email)
            try:
                res = await send_newsletter_alert_email(to_email, subject, text_body, cfg)
                if res.get("ok"):
                    sent += 1
                else:
                    failed += 1
                    last_error = str(res.get("error") or res.get("reason") or "Send failed")
            except Exception as exc:
                failed += 1
                last_error = str(exc)
        return {
            "ok": failed == 0,
            "total": len(seen),
            "sent": sent,
            "failed": failed,
            "unconfigured": False,
            "lastError": last_error,
        }

    async def run_due_room_releases() -> Dict[str, Any]:
        if dispatch_lock.locked():
            return {"busy": True, "tournamentsProcessed": 0, "sent": 0}
        async with dispatch_lock:
            store = get_store()
            now_ms = int(time.time() * 1000)
            due = store.list_tournaments_due_for_room_release(now_ms)
            total_sent = 0
            processed = 0
            for secret_row in due:
                if int(secret_row.get("roomReleasedAt", 0) or 0) > 0:
                    pending = store.list_registrations_for_room_dispatch(secret_row["id"], only_unnotified=True)
                    if not pending:
                        continue
                summary = await _dispatch_room_for_tournament(store, secret_row, force_all=False)
                total_sent += summary["sent"]
                processed += 1
            return {"busy": False, "tournamentsProcessed": processed, "sent": total_sent}

    def _enrich_user_registration_room(
        reg: Dict[str, Any], secrets_by_tid: Dict[str, Dict[str, Any]], now_ms: int
    ) -> Dict[str, Any]:
        sec = secrets_by_tid.get(str(reg.get("tournamentId", "")))
        if not sec or not (sec.get("roomIdEnc") and sec.get("roomPasswordEnc")):
            return reg
        rel_at = int(sec.get("roomReleaseAt", 0) or 0)
        if reg.get("status") != "Approved" or rel_at <= 0:
            return reg
        if now_ms < rel_at:
            return {**reg, "roomReleasePending": {"releaseAt": rel_at}}
        room_id = decrypt_room_secret(sec["roomIdEnc"], cfg)
        room_pw = decrypt_room_secret(sec["roomPasswordEnc"], cfg)
        if not (room_id and room_pw):
            return reg
        return {
            **reg,
            "roomCredentials": {
                "roomId": room_id,
                "roomPassword": room_pw,
                "releasedAt": int(sec.get("roomReleasedAt") or rel_at),
            },
        }

    async def _sync_tournament_sheet_safe(
        store: StoreType, tournament_id: str, force: bool = False
    ) -> Optional[Dict[str, Any]]:
        tid = str(tournament_id or "").strip()
        if not tid:
            return None
        site_settings = store.get_site_settings()
        if not force and not bool(site_settings.get("googleSheetAutoSync", True)):
            return None
        per_t_urls = site_settings.get("googleSheetTournamentUrls") or {}
        if not isinstance(per_t_urls, dict):
            per_t_urls = {}
        has_target = bool(
            str(per_t_urls.get(tid) or "").strip()
            or str(site_settings.get("googleSheetUrl") or "").strip()
            or cfg.google_sheet_id
            or str(site_settings.get("googleSheetWebhookUrl") or "").strip()
            or cfg.google_sheet_webhook_url
        )
        if not has_target:
            return None

        tournaments = store.list_tournaments()
        tournament = next((t for t in tournaments if str(t.get("id", "")) == tid), None)
        if not tournament:
            tournament = store.get_tournament(tid)
        if not tournament:
            return None

        regs = store.list_registrations(tournament_id=tid, limit=2000)
        sync_state = dict(site_settings.get("googleSheetSyncState") or {})
        try:
            res = await sync_tournament_to_google_sheet(
                cfg=cfg,
                site_settings=site_settings,
                tournament=tournament,
                all_tournaments=tournaments,
                registrations=regs,
            )
            sync_state[tid] = res
            store.update_site_settings({"googleSheetSyncState": sync_state})
            return res
        except Exception as exc:
            err_msg = str(exc) or "Sync failed."
            logger.warning("Google Sheet sync failed for tournament %s: %s", tid, err_msg)
            prev = dict(sync_state.get(tid) or {})
            prev.update(
                {
                    "ok": False,
                    "tournamentId": tid,
                    "lastError": err_msg[:260],
                    "lastAttemptAt": int(time.time() * 1000),
                }
            )
            sync_state[tid] = prev
            try:
                store.update_site_settings({"googleSheetSyncState": sync_state})
            except Exception:
                pass
            return prev

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        get_store()

        async def _scheduler_loop() -> None:
            while True:
                try:
                    await run_due_room_releases()
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.warning("Scheduled room release pass failed: %s", exc)
                await asyncio.sleep(15.0)

        scheduler_task = asyncio.create_task(_scheduler_loop())
        try:
            yield
        finally:
            scheduler_task.cancel()
            try:
                await scheduler_task
            except asyncio.CancelledError:
                pass

    app = FastAPI(title="UEC Backend API", lifespan=lifespan)
    app.state.dispatch_due_rooms = run_due_room_releases

    app.add_middleware(GZipMiddleware, minimum_size=500)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.allow_origins,
        allow_origin_regex=cfg.allow_origin_regex,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/api/health")
    async def health() -> dict:
        store = get_store()
        return {"status": "ok", "dbBackend": store.backend_name}

    @app.get("/api/config")
    async def client_config(response: Response) -> dict:
        response.headers["Cache-Control"] = "public, max-age=300, stale-while-revalidate=600"
        return {
            "firebaseEnabled": cfg.firebase_enabled,
            "firebaseConfig": cfg.firebase_config if cfg.firebase_enabled else {},
            "razorpayEnabled": cfg.razorpay_enabled,
            "razorpayKeyId": cfg.razorpay_key_id if cfg.razorpay_enabled else "",
        }

    @app.get("/api/site-data")
    async def site_data(response: Response) -> dict:
        response.headers["Cache-Control"] = "no-cache"
        now = time.monotonic()
        cached = site_data_cache["payload"]
        if cached is not None and now < site_data_cache["expires_at"]:
            return cached
        store = get_store()
        public_settings = {
            k: v
            for k, v in store.get_site_settings().items()
            if not k.startswith("googleSheet")
        }
        payload = {
            "settings": public_settings,
            "tournaments": store.list_tournaments(),
            "blog": store.list_blog_posts(),
            "team": store.list_team_members(),
        }
        site_data_cache["payload"] = payload
        site_data_cache["expires_at"] = now + SITE_DATA_CACHE_TTL_SECONDS
        return payload

    @app.get("/api/auth/me")
    async def auth_me(request: Request) -> dict:
        store = get_store()
        user = get_current_user(request, cfg)
        if user and store.is_member_banned(user["uid"]):
            return {"authenticated": False, "user": None, "banned": True}
        return {"authenticated": bool(user), "user": user}

    @app.post("/api/auth/firebase")
    async def auth_firebase(body: FirebaseAuthRequest, response: Response) -> dict:
        store = get_store()
        user = verify_firebase_id_token(body.id_token, cfg)
        if store.is_member_banned(user["uid"]):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Your account is banned from UEC.")

        store.upsert_member(
            uid=user["uid"],
            name=user["name"],
            email=user.get("email", ""),
            photo_url=user.get("photoURL", ""),
        )
        session_token = create_session_token(user, cfg.session_secret, cfg.session_max_age)
        cookie_secure = cfg.cookie_secure or cfg.cookie_samesite == "none"
        response.set_cookie(
            key=cfg.session_cookie_name,
            value=session_token,
            max_age=cfg.session_max_age,
            httponly=True,
            samesite=cfg.cookie_samesite,
            secure=cookie_secure,
            path="/",
        )
        return {"authenticated": True, "user": user, "sessionToken": session_token}

    @app.post("/api/auth/logout")
    async def auth_logout(response: Response) -> dict:
        cookie_secure = cfg.cookie_secure or cfg.cookie_samesite == "none"
        response.delete_cookie(
            key=cfg.session_cookie_name,
            path="/",
            samesite=cfg.cookie_samesite,
            secure=cookie_secure,
        )
        return {"authenticated": False}

    @app.get("/api/chat/messages")
    async def list_messages(limit: int = 80) -> dict:
        store = get_store()
        bounded = max(1, min(limit, 100))
        return {"messages": store.get_recent_messages(limit=bounded)}

    @app.post("/api/chat/messages", status_code=status.HTTP_201_CREATED)
    async def post_message(body: ChatMessageRequest, request: Request) -> dict:
        store = get_store()
        user = get_current_user(request, cfg)
        if not user:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Sign in with Google to send messages.",
            )
        if store.is_member_banned(user["uid"]):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You are banned from chatting.",
            )
        site_cfg = store.get_site_settings()
        if not site_cfg.get("chatEnabled", True) and not user.get("isAdmin"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Global chat is currently paused by admins.",
            )
        cleaned = body.text.strip()[:400]
        if not cleaned:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Message cannot be empty.",
            )
        msg = store.insert_message(uid=user["uid"], name=user["name"], text=cleaned)
        await manager.broadcast({"type": "message", "message": msg})
        return {"message": msg}

    @app.get("/api/tournaments/my-registrations")
    async def my_tournament_registrations(request: Request) -> dict:
        store = get_store()
        user = get_current_user(request, cfg)
        if not user:
            return {"registrations": []}
        try:
            await run_due_room_releases()
        except Exception as exc:
            logger.warning("Lazy room release check skipped: %s", exc)
        regs = store.list_user_registrations(user["uid"])
        secrets_by_tid = store.list_tournament_room_secrets()
        now_ms = int(time.time() * 1000)
        enriched = [_enrich_user_registration_room(r, secrets_by_tid, now_ms) for r in regs]
        return {"registrations": enriched}

    @app.post("/api/create-order")
    async def api_create_order(body: CreateOrderRequest) -> dict:
        if body.amount < 100:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Minimum amount is 100 paise.",
            )
        if not cfg.razorpay_enabled:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Razorpay API credentials are not configured.",
            )
        receipt = body.receipt.strip() or f"uec_order_{int(time.time())}"
        order = await create_razorpay_order(
            amount_paise=body.amount,
            receipt=receipt,
            notes={},
            cfg=cfg,
            currency=body.currency,
        )
        return {
            "order_id": order["id"],
            "amount": order.get("amount", body.amount),
            "currency": order.get("currency", body.currency),
            "key_id": cfg.razorpay_key_id,
        }

    @app.post("/api/verify-payment")
    async def api_verify_payment(body: VerifyPaymentRequest) -> dict:
        order_id = body.razorpay_order_id.strip()
        payment_id = body.razorpay_payment_id.strip()
        signature = body.razorpay_signature.strip()
        if not (order_id and payment_id and signature):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Missing razorpay_order_id, razorpay_payment_id, or razorpay_signature.",
            )
        if not cfg.razorpay_enabled:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Razorpay API credentials are not configured.",
            )
        if not verify_razorpay_signature(order_id, payment_id, signature, cfg.razorpay_key_secret):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid payment signature.",
            )
        return {
            "verified": True,
            "razorpay_order_id": order_id,
            "razorpay_payment_id": payment_id,
        }

    @app.post("/api/tournaments/{tournament_id}/razorpay-order")
    async def create_tournament_razorpay_order(
        tournament_id: str, body: TournamentRegisterRequest, request: Request
    ) -> dict:
        store = get_store()
        user, tournament = _validate_registration_eligibility(
            store, tournament_id, get_current_user(request, cfg)
        )
        fields = _clean_registration_fields(body)
        amount_paise = parse_entry_fee_paise(tournament.get("entryFee", ""))
        if amount_paise <= 0:
            return {"free": True, "amountPaise": 0}
        if not cfg.razorpay_enabled:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Razorpay payment gateway is not configured.",
            )
        if amount_paise < 100:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Minimum online entry fee is ₹1.",
            )

        try:
            hold = store.reserve_slot_hold(tournament["id"], user["uid"])
        except (TournamentNotFoundError, TournamentClosedError, DuplicateRegistrationError, SlotFullError) as exc:
            _raise_slot_http_error(exc)

        receipt = f"uec_{tournament['id']}_{int(time.time())}"
        notes = {
            "tournamentId": str(tournament["id"]),
            "uid": user["uid"],
            "teamName": fields["team_name"],
        }
        try:
            order = await create_razorpay_order(amount_paise, receipt, notes, cfg)
        except Exception:
            store.release_slot_hold(tournament["id"], user["uid"])
            invalidate_site_data_cache()
            raise
        invalidate_site_data_cache()
        return {
            "free": False,
            "keyId": cfg.razorpay_key_id,
            "orderId": order["id"],
            "amountPaise": amount_paise,
            "currency": order.get("currency", "INR"),
            "tournamentTitle": tournament["title"],
            "holdExpiresAt": hold["expiresAt"],
        }

    @app.delete("/api/tournaments/{tournament_id}/razorpay-hold")
    async def release_tournament_razorpay_hold(tournament_id: str, request: Request) -> dict:
        store = get_store()
        user = get_current_user(request, cfg)
        if not user:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Sign in required.")
        store.release_slot_hold(tournament_id, user["uid"])
        invalidate_site_data_cache()
        return {"released": True}

    @app.post("/api/tournaments/{tournament_id}/register", status_code=status.HTTP_201_CREATED)
    async def register_tournament(
        tournament_id: str, body: TournamentRegisterRequest, request: Request
    ) -> dict:
        store = get_store()
        user, tournament = _validate_registration_eligibility(
            store, tournament_id, get_current_user(request, cfg)
        )
        fields = _clean_registration_fields(body)
        amount_paise = parse_entry_fee_paise(tournament.get("entryFee", ""))

        rzp_order_id = body.razorpayOrderId.strip()[:80]
        rzp_payment_id = body.razorpayPaymentId.strip()[:80]
        rzp_signature = body.razorpaySignature.strip()[:140]

        site_settings = store.get_site_settings()
        upi_scanner_active = bool(
            site_settings.get("upiScannerEnabled") and str(site_settings.get("upiId") or "").strip()
        )

        if amount_paise > 0 and cfg.razorpay_enabled:
            if not (rzp_order_id and rzp_payment_id and rzp_signature):
                raise HTTPException(
                    status_code=status.HTTP_402_PAYMENT_REQUIRED,
                    detail="Complete Razorpay payment to confirm your registration.",
                )
            await verify_razorpay_payment(
                order_id=rzp_order_id,
                payment_id=rzp_payment_id,
                signature=rzp_signature,
                expected_amount_paise=amount_paise,
                tournament_id=tournament["id"],
                uid=user["uid"],
                cfg=cfg,
            )
            payment_ref = rzp_payment_id
            payment_status = "Paid"
            reg_status = "Approved"
        elif amount_paise > 0 and upi_scanner_active:
            payment_ref = fields["payment_ref"]
            if not payment_ref:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="Enter your UPI UTR / Transaction ID after scanning the QR code.",
                )
            payment_status = "Manual"
            reg_status = "Pending"
        elif amount_paise == 0:
            payment_ref = fields["payment_ref"]
            payment_status = "Free"
            reg_status = "Pending"
        else:
            payment_ref = fields["payment_ref"]
            payment_status = "Manual" if payment_ref else "Pending"
            reg_status = "Pending"

        try:
            reg = store.create_registration(
                tournament_id=tournament["id"],
                tournament_title=tournament["title"],
                game=tournament["game"],
                uid=user["uid"],
                user_name=user["name"],
                user_email=user.get("email", ""),
                team_name=fields["team_name"],
                captain_ign=fields["captain_ign"],
                in_game_id=fields["in_game_id"],
                squad_players=fields["squad_players"],
                contact=fields["contact"],
                payment_ref=payment_ref,
                payment_status=payment_status,
                razorpay_order_id=rzp_order_id,
                razorpay_payment_id=rzp_payment_id,
                amount_paise=amount_paise if payment_status == "Paid" else 0,
                status_label=reg_status,
            )
        except (TournamentNotFoundError, TournamentClosedError, DuplicateRegistrationError, SlotFullError) as exc:
            _raise_slot_http_error(exc)
        reg = await _dispatch_single_registration_if_released(store, reg)
        if reg.get("status") == "Approved":
            await _sync_tournament_sheet_safe(store, str(tournament["id"]), force=False)
            await _send_approval_mail_safe(store, reg, tournament=tournament)
        invalidate_site_data_cache()
        return {"registration": reg}

    # --- Admin APIs ---

    @app.get("/api/admin/overview")
    async def admin_overview(request: Request) -> dict:
        store = get_store()
        require_admin(request, cfg)
        try:
            await run_due_room_releases()
        except Exception as exc:
            logger.warning("Admin room release check skipped: %s", exc)
        tournaments = store.list_tournaments()
        registrations = store.list_registrations(limit=250)
        secrets_by_tid = store.list_tournament_room_secrets()
        approved_counts: Dict[str, int] = {}
        notified_counts: Dict[str, int] = {}
        for r in registrations:
            tid_key = str(r.get("tournamentId", ""))
            if r.get("status") == "Approved":
                approved_counts[tid_key] = approved_counts.get(tid_key, 0) + 1
                if int(r.get("roomNotifiedAt", 0) or 0) > 0:
                    notified_counts[tid_key] = notified_counts.get(tid_key, 0) + 1

        enriched_tournaments = []
        for t in tournaments:
            sec = secrets_by_tid.get(str(t.get("id", "")), {})
            room_id_plain = decrypt_room_secret(sec.get("roomIdEnc", ""), cfg)
            room_pw_plain = decrypt_room_secret(sec.get("roomPasswordEnc", ""), cfg)
            enriched_tournaments.append(
                {
                    **t,
                    "roomId": room_id_plain,
                    "roomPassword": room_pw_plain,
                    "roomReleaseAt": int(sec.get("roomReleaseAt", 0) or 0),
                    "roomReleasedAt": int(sec.get("roomReleasedAt", 0) or 0),
                    "roomUpdatedAt": int(sec.get("roomUpdatedAt", 0) or 0),
                    "eligibleCount": approved_counts.get(str(t.get("id", "")), 0),
                    "notifiedCount": notified_counts.get(str(t.get("id", "")), 0),
                }
            )
        admin_settings = store.get_site_settings()
        if not admin_settings.get("googleSheetUrl") and cfg.google_sheet_id:
            admin_settings["googleSheetUrl"] = normalize_google_sheet_url(cfg.google_sheet_id)
        return {
            "dbBackend": store.backend_name,
            "whatsappEnabled": cfg.whatsapp_enabled,
            "mailEnabled": cfg.mail_enabled,
            "googleSheetsServiceEmail": get_service_account_email(cfg),
            "stats": store.get_stats(),
            "settings": admin_settings,
            "tournaments": enriched_tournaments,
            "registrations": registrations,
            "blog": store.list_blog_posts(),
            "team": store.list_team_members(),
            "members": store.list_members(),
            "messages": store.get_recent_messages(limit=100),
            "newsletter": store.list_newsletter_subscribers(),
        }

    @app.post("/api/newsletter", status_code=status.HTTP_201_CREATED)
    async def subscribe_newsletter_public(body: NewsletterSubscribeRequest) -> dict:
        email = (body.email or "").strip().lower()
        if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email) or len(email) > 120:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Enter a valid email address.",
            )
        store = get_store()
        item = store.subscribe_newsletter(email=email, source=body.source or "site")
        return {"subscribed": True, "subscriber": item}

    @app.get("/api/admin/newsletter")
    async def admin_list_newsletter(request: Request) -> dict:
        store = get_store()
        require_admin(request, cfg)
        return {"subscribers": store.list_newsletter_subscribers()}

    @app.delete("/api/admin/newsletter/{sub_id}")
    async def admin_delete_newsletter(sub_id: str, request: Request) -> dict:
        store = get_store()
        require_admin(request, cfg)
        deleted = store.delete_newsletter_subscriber(sub_id)
        if not deleted:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Subscriber not found.")
        return {"deleted": True, "id": sub_id}

    @app.post("/api/admin/newsletter/send-alert")
    async def admin_send_newsletter_alert(body: NewsletterBroadcastRequest, request: Request) -> dict:
        store = get_store()
        require_admin(request, cfg)
        if not cfg.mail_enabled:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Mail transport not configured. Set UEC_MAIL_WEBHOOK_URL or SMTP credentials in backend/.env.",
            )
        subj_raw = (body.subject or "").strip()
        msg_raw = (body.message or "").strip()
        if not subj_raw or not msg_raw:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Subject and message are required.",
            )
        link_raw = (body.linkUrl or "").strip()[:400]
        if link_raw and not (
            link_raw.lower().startswith(("https://", "http://", "/"))
            or re.match(r"^[a-z0-9._-]+\.html([#?].*)?$", link_raw, re.IGNORECASE)
        ):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Link URL must start with https://, http://, /, or be a .html page.",
            )
        subj, text_body = build_newsletter_custom_email_content(subj_raw, msg_raw, link_raw)
        return await _broadcast_newsletter_alert(store, subj, text_body)

    @app.put("/api/admin/settings")
    async def admin_update_settings(body: SiteSettingsUpdateRequest, request: Request) -> dict:
        store = get_store()
        require_admin(request, cfg)
        raw_updates: Dict[str, Any] = {
            k: v for k, v in body.model_dump().items() if v is not None
        }
        if "newsletterAutoAlert" in raw_updates:
            raw_updates["newsletterAutoAlert"] = bool(raw_updates["newsletterAutoAlert"])
        if "discordServerId" in raw_updates:
            raw_updates["discordServerId"] = re.sub(r"[^0-9]", "", str(raw_updates["discordServerId"] or ""))[:32]
        if "announcementPopupEnabled" in raw_updates:
            raw_updates["announcementPopupEnabled"] = bool(raw_updates["announcementPopupEnabled"])
        if "announcementPopupTitle" in raw_updates:
            raw_updates["announcementPopupTitle"] = str(raw_updates["announcementPopupTitle"] or "").strip()[:120]
        if "announcementPopupMessage" in raw_updates:
            raw_updates["announcementPopupMessage"] = str(raw_updates["announcementPopupMessage"] or "").strip()[:600]
        if "announcementPopupButtonText" in raw_updates:
            raw_updates["announcementPopupButtonText"] = str(raw_updates["announcementPopupButtonText"] or "").strip()[:50]
        if "announcementPopupImageUrl" in raw_updates:
            popup_img = str(raw_updates["announcementPopupImageUrl"] or "").strip()[:500]
            if popup_img and not (
                popup_img.lower().startswith(("https://", "http://", "/"))
                or re.match(r"^[a-z0-9._/-]+\.(png|jpe?g|webp|gif|svg)(\?.*)?$", popup_img, re.IGNORECASE)
            ):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="Popup image URL must start with https://, http://, or /.",
                )
            raw_updates["announcementPopupImageUrl"] = popup_img
        if "announcementPopupButtonUrl" in raw_updates:
            popup_btn_url = str(raw_updates["announcementPopupButtonUrl"] or "").strip()[:500]
            if popup_btn_url and not (
                popup_btn_url == "#"
                or popup_btn_url.lower().startswith(("https://", "http://", "/"))
                or re.match(r"^[a-z0-9._-]+\.html([#?].*)?$", popup_btn_url, re.IGNORECASE)
            ):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="Popup button link must start with https://, http://, /, or be a .html page.",
                )
            raw_updates["announcementPopupButtonUrl"] = popup_btn_url
        if "broadcastOverlayKey" in raw_updates:
            raw_updates["broadcastOverlayKey"] = (str(raw_updates["broadcastOverlayKey"] or "default").strip()[:64]) or "default"
        if "upiId" in raw_updates:
            raw_updates["upiId"] = re.sub(r"\s+", "", str(raw_updates["upiId"] or ""))[:80]
        if "upiPayeeName" in raw_updates:
            raw_updates["upiPayeeName"] = str(raw_updates["upiPayeeName"] or "").strip()[:60] or "Unite Esports Community"
        if "legalEntityName" in raw_updates:
            raw_updates["legalEntityName"] = str(raw_updates["legalEntityName"] or "").strip()[:100] or "UNITE ESPORTS COMMUNITY (UEC)"
        if "supportPhone" in raw_updates:
            raw_updates["supportPhone"] = str(raw_updates["supportPhone"] or "").strip()[:30]
        if "businessAddress" in raw_updates:
            raw_updates["businessAddress"] = str(raw_updates["businessAddress"] or "").strip()[:240]
        if "googleSheetUrl" in raw_updates:
            raw_url = str(raw_updates["googleSheetUrl"] or "").strip()
            if raw_url:
                normalized = normalize_google_sheet_url(raw_url)
                if not normalized:
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                        detail="Enter a valid Google Sheets URL or Spreadsheet ID.",
                    )
                raw_updates["googleSheetUrl"] = normalized
            else:
                raw_updates["googleSheetUrl"] = ""
        if "googleSheetWebhookUrl" in raw_updates:
            wh = str(raw_updates["googleSheetWebhookUrl"] or "").strip()[:400]
            if wh and not wh.lower().startswith(("https://", "http://")):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="Webhook URL must start with https://.",
                )
            raw_updates["googleSheetWebhookUrl"] = wh
        if "googleSheetTournamentUrls" in raw_updates:
            raw_map = raw_updates.get("googleSheetTournamentUrls") or {}
            clean_map: Dict[str, str] = {}
            if isinstance(raw_map, dict):
                for k, v in raw_map.items():
                    v_str = str(v or "").strip()
                    if not v_str:
                        continue
                    norm = normalize_google_sheet_url(v_str)
                    if not norm:
                        raise HTTPException(
                            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                            detail="Enter a valid Google Sheets URL or Spreadsheet ID.",
                        )
                    clean_map[str(k).strip()] = norm
            raw_updates["googleSheetTournamentUrls"] = clean_map
        updated = store.update_site_settings(raw_updates)
        invalidate_site_data_cache()
        if "chatEnabled" in raw_updates:
            await manager.broadcast({"type": "chat_status", "chatEnabled": bool(updated.get("chatEnabled", True))})
        return {"settings": updated}

    @app.post("/api/admin/tournaments", status_code=status.HTTP_201_CREATED)
    async def admin_create_tournament(body: TournamentCreateRequest, request: Request) -> dict:
        store = get_store()
        require_admin(request, cfg)
        title = body.title.strip()
        game = body.game.strip()
        if not title or not game:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Title and game are required.")
        item = store.create_tournament(
            title=title[:80],
            game=game[:40],
            schedule=body.schedule.strip()[:60],
            status_label=body.status.strip()[:24] or "Upcoming",
            prize=body.prize.strip()[:40],
            register_url=body.registerUrl.strip()[:200],
            max_slots=max(0, min(body.maxSlots, 500)),
            entry_fee=body.entryFee.strip()[:40],
            qr_code_url=body.qrCodeUrl.strip()[:300],
        )
        invalidate_site_data_cache()
        alert_summary: Optional[Dict[str, Any]] = None
        site_settings = store.get_site_settings()
        if (
            bool(site_settings.get("newsletterAutoAlert", True))
            and item.get("status") in ("Open", "Upcoming", "Live")
            and cfg.mail_enabled
        ):
            try:
                subj, text_body = build_newsletter_tournament_email_content(item)
                alert_summary = await _broadcast_newsletter_alert(store, subj, text_body)
            except Exception as exc:
                logger.warning("Tournament newsletter alert failed: %s", exc)
        return {"tournament": item, "newsletterAlert": alert_summary}

    @app.patch("/api/admin/registrations/{reg_id}")
    async def admin_patch_registration(
        reg_id: str, body: RegistrationStatusRequest, request: Request
    ) -> dict:
        store = get_store()
        require_admin(request, cfg)
        status_clean = body.status.strip()
        if status_clean not in ("Pending", "Approved", "Rejected"):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Status must be Pending, Approved, or Rejected.",
            )
        prev_reg = store.get_registration_by_id(reg_id)
        if not prev_reg:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Registration not found.")
        if not store.update_registration_status(reg_id, status_clean):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Registration not found.")
        notified = False
        mail_sent = False
        if status_clean == "Approved":
            reg = store.get_registration_by_id(reg_id)
            if reg:
                updated_reg = await _dispatch_single_registration_if_released(store, reg)
                notified = int(updated_reg.get("roomNotifiedAt", 0) or 0) > 0
                if prev_reg.get("status") != "Approved":
                    mail_sent = await _send_approval_mail_safe(store, updated_reg)
        sheet_synced = False
        if status_clean == "Approved" or prev_reg.get("status") == "Approved":
            res = await _sync_tournament_sheet_safe(store, str(prev_reg.get("tournamentId", "")), force=False)
            sheet_synced = bool(res and res.get("ok"))
        invalidate_site_data_cache()
        return {
            "updated": True,
            "status": status_clean,
            "roomNotified": notified,
            "sheetSynced": sheet_synced,
            "mailSent": mail_sent,
        }

    @app.put("/api/admin/tournaments/{tournament_id}/room")
    async def admin_set_tournament_room(
        tournament_id: str, body: TournamentRoomRequest, request: Request
    ) -> dict:
        store = get_store()
        require_admin(request, cfg)
        room_id = body.roomId.strip()[:80]
        room_password = body.roomPassword.strip()[:80]
        if not room_id or not room_password:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Room ID and Room Password are required.",
            )
        now_ms = int(time.time() * 1000)
        release_at = now_ms if body.releaseNow else max(0, int(body.releaseAt or 0))
        if release_at <= 0:
            release_at = now_ms

        existing_secret = store.get_tournament_room_secret(tournament_id)
        if existing_secret is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tournament not found.")

        old_id = decrypt_room_secret(existing_secret.get("roomIdEnc", ""), cfg)
        old_pw = decrypt_room_secret(existing_secret.get("roomPasswordEnc", ""), cfg)
        creds_changed = (old_id != room_id) or (old_pw != room_password)

        saved = store.set_tournament_room_credentials(
            tournament_id=tournament_id,
            room_id_enc=encrypt_room_secret(room_id, cfg),
            room_password_enc=encrypt_room_secret(room_password, cfg),
            release_at_ms=release_at,
            reset_notifications=creds_changed,
        )
        if saved is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tournament not found.")

        dispatch_summary = {"sent": 0, "failed": 0, "skipped": 0, "unconfigured": not cfg.whatsapp_enabled}
        if release_at <= int(time.time() * 1000):
            dispatch_summary = await _dispatch_room_for_tournament(store, saved, force_all=False)
            saved = store.get_tournament_room_secret(tournament_id) or saved

        invalidate_site_data_cache()
        return {
            "room": {
                "tournamentId": str(tournament_id),
                "roomId": room_id,
                "roomPassword": room_password,
                "roomReleaseAt": int(saved.get("roomReleaseAt", 0) or 0),
                "roomReleasedAt": int(saved.get("roomReleasedAt", 0) or 0),
            },
            "dispatch": dispatch_summary,
        }

    @app.post("/api/admin/tournaments/{tournament_id}/room/notify")
    async def admin_notify_tournament_room(tournament_id: str, request: Request) -> dict:
        store = get_store()
        require_admin(request, cfg)
        secret = store.get_tournament_room_secret(tournament_id)
        if not secret:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tournament not found.")
        if not (secret.get("roomIdEnc") and secret.get("roomPasswordEnc")):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Save Room ID and Password before sending notifications.",
            )
        summary = await _dispatch_room_for_tournament(store, secret, force_all=False)
        invalidate_site_data_cache()
        return {"dispatch": summary}

    @app.post("/api/admin/tournaments/{tournament_id}/room/send-mails")
    async def admin_send_tournament_room_mails(
        tournament_id: str,
        request: Request,
        body: Optional[SendRoomMailsRequest] = None,
    ) -> dict:
        store = get_store()
        require_admin(request, cfg)
        if not cfg.mail_enabled:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Mail transport not configured. Set UEC_MAIL_WEBHOOK_URL or SMTP credentials in backend/.env.",
            )
        secret = store.get_tournament_room_secret(tournament_id)
        if not secret:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tournament not found.")
        room_id = decrypt_room_secret(secret.get("roomIdEnc", ""), cfg)
        room_pw = decrypt_room_secret(secret.get("roomPasswordEnc", ""), cfg)
        if not (room_id and room_pw):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Save Room ID and Password before emailing squads.",
            )

        resend = bool(body and body.resend)
        regs = store.list_registrations_for_room_dispatch(secret["id"], only_unnotified=False)
        room_log = {} if resend else load_sent_log(DEFAULT_ROOM_SENT_LOG_PATH)

        sent = 0
        already_sent = 0
        no_email = 0
        failed = 0
        last_error = ""
        for reg in regs:
            ok_mail, st_mail = await _send_room_mail_for_reg(
                reg, secret, room_id, room_pw, room_log, force=resend
            )
            if ok_mail:
                sent += 1
            elif st_mail == "already_sent":
                already_sent += 1
            elif st_mail in ("no_email", "skipped"):
                no_email += 1
            else:
                failed += 1
                last_error = st_mail

        return {
            "ok": failed == 0,
            "eligibleTotal": len(regs),
            "sent": sent,
            "skippedAlreadySent": already_sent,
            "skippedNoEmail": no_email,
            "failed": failed,
            "lastError": last_error,
        }

    @app.delete("/api/admin/registrations/{reg_id}")
    async def admin_delete_registration(reg_id: str, request: Request) -> dict:
        store = get_store()
        require_admin(request, cfg)
        existing = store.get_registration_by_id(reg_id)
        if not existing or not store.delete_registration(reg_id):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Registration not found.")
        if existing.get("status") == "Approved":
            await _sync_tournament_sheet_safe(store, str(existing.get("tournamentId", "")), force=False)
        invalidate_site_data_cache()
        return {"deleted": True}

    @app.post("/api/admin/registrations/send-mails")
    async def admin_send_approval_mails(body: SendApprovalMailsRequest, request: Request) -> dict:
        store = get_store()
        require_admin(request, cfg)
        if not cfg.mail_enabled:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Mail transport not configured. Set UEC_MAIL_WEBHOOK_URL or SMTP credentials in backend/.env.",
            )
        target_tid = (body.tournamentId or "").strip() or None
        tournaments = {str(t.get("id")): t for t in store.list_tournaments()}
        registrations = store.list_registrations(tournament_id=target_tid, limit=2000)
        approved = [r for r in registrations if str(r.get("status") or "") == "Approved"]
        sent_log = {} if body.resend else load_sent_log(DEFAULT_SENT_LOG_PATH)

        sent = 0
        skipped_already_sent = 0
        skipped_no_email = 0
        failed = 0
        last_error = ""

        for reg in approved:
            reg_id = str(reg.get("id") or "")
            to_email = str(reg.get("userEmail") or "").strip()
            if not is_valid_email(to_email):
                skipped_no_email += 1
                continue
            if not body.resend and reg_id in sent_log:
                skipped_already_sent += 1
                continue
            tournament = tournaments.get(str(reg.get("tournamentId") or ""))
            res = await send_approval_email(reg, tournament, cfg)
            if res.get("ok"):
                sent += 1
                sent_log = mark_sent_in_log(reg, path=DEFAULT_SENT_LOG_PATH, sent_map=sent_log)
            else:
                failed += 1
                last_error = str(res.get("error") or res.get("reason") or "Send failed")

        return {
            "ok": failed == 0,
            "approvedTotal": len(approved),
            "sent": sent,
            "skippedAlreadySent": skipped_already_sent,
            "skippedNoEmail": skipped_no_email,
            "failed": failed,
            "lastError": last_error,
        }

    @app.post("/api/admin/registrations/{reg_id}/send-mail")
    async def admin_send_single_approval_mail(reg_id: str, request: Request) -> dict:
        store = get_store()
        require_admin(request, cfg)
        if not cfg.mail_enabled:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Mail transport not configured. Set UEC_MAIL_WEBHOOK_URL or SMTP credentials in backend/.env.",
            )
        reg = store.get_registration_by_id(reg_id)
        if not reg:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Registration not found.")
        if reg.get("status") != "Approved":
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Only Approved registrations can receive approval emails.",
            )
        if not is_valid_email(str(reg.get("userEmail") or "")):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="This registration does not have a valid email address.",
            )
        tid = str(reg.get("tournamentId") or "")
        tournament = store.get_tournament(tid)
        res = await send_approval_email(reg, tournament, cfg)
        if not res.get("ok"):
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=str(res.get("error") or res.get("reason") or "Failed to send approval email."),
            )
        mark_sent_in_log(reg, path=DEFAULT_SENT_LOG_PATH)
        return {"ok": True, "to": reg.get("userEmail", "")}

    @app.put("/api/admin/tournaments/{tournament_id}/sheet")
    async def admin_set_tournament_sheet(
        tournament_id: str, body: TournamentSheetUrlRequest, request: Request
    ) -> dict:
        store = get_store()
        require_admin(request, cfg)
        tournament = store.get_tournament(tournament_id)
        if not tournament:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tournament not found.")
        raw_url = (body.sheetUrl or "").strip()
        site_settings = store.get_site_settings()
        per_t_urls = dict(site_settings.get("googleSheetTournamentUrls") or {})
        if raw_url:
            normalized = normalize_google_sheet_url(raw_url)
            if not normalized:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="Enter a valid Google Sheets URL or Spreadsheet ID.",
                )
            per_t_urls[str(tournament_id)] = normalized
        else:
            per_t_urls.pop(str(tournament_id), None)
        store.update_site_settings({"googleSheetTournamentUrls": per_t_urls})
        sync_res = await _sync_tournament_sheet_safe(store, str(tournament_id), force=True)
        return {
            "tournamentId": str(tournament_id),
            "sheetUrl": per_t_urls.get(str(tournament_id), ""),
            "syncResult": sync_res,
        }

    @app.post("/api/admin/sheets/sync")
    async def admin_sync_google_sheets(body: SheetSyncRequest, request: Request) -> dict:
        store = get_store()
        require_admin(request, cfg)
        site_settings = store.get_site_settings()
        tournaments = store.list_tournaments()
        target_tid = (body.tournamentId or "").strip()

        if target_tid:
            selected = [t for t in tournaments if str(t.get("id", "")) == target_tid]
            if not selected:
                t_single = store.get_tournament(target_tid)
                if not t_single:
                    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tournament not found.")
                selected = [t_single]
        else:
            selected = tournaments

        results: List[Dict[str, Any]] = []
        synced_count = 0
        failed_count = 0
        for t in selected:
            res = await _sync_tournament_sheet_safe(store, str(t.get("id", "")), force=True)
            if res is None:
                res = {"ok": False, "tournamentId": str(t.get("id", "")), "lastError": "No linked Google Sheet URL configured."}
            results.append(res)
            if res.get("ok"):
                synced_count += 1
            else:
                failed_count += 1

        if not selected:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Create at least one tournament before syncing.",
            )

        updated_settings = store.get_site_settings()
        return {
            "ok": failed_count == 0,
            "syncedCount": synced_count,
            "failedCount": failed_count,
            "results": results,
            "syncState": updated_settings.get("googleSheetSyncState") or {},
        }

    @app.get("/api/admin/registrations/export.xlsx")
    async def admin_export_approved_xlsx(request: Request, tournamentId: str = "") -> Response:
        store = get_store()
        require_admin(request, cfg)
        tournaments = store.list_tournaments()
        regs = store.list_registrations(tournament_id=tournamentId.strip() or None, limit=2000)
        xlsx_bytes = build_approved_xlsx_bytes(
            tournaments=tournaments,
            registrations=regs,
            tournament_id_filter=tournamentId.strip(),
        )
        filename = (
            f"uec-approved-tournament-{re.sub(r'[^a-zA-Z0-9_-]', '', tournamentId)}.xlsx"
            if tournamentId.strip()
            else "uec-approved-players.xlsx"
        )
        return Response(
            content=xlsx_bytes,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    @app.patch("/api/admin/tournaments/{tournament_id}")
    async def admin_patch_tournament(tournament_id: str, body: TournamentStatusRequest, request: Request) -> dict:
        store = get_store()
        require_admin(request, cfg)
        if not store.update_tournament_status(tournament_id, body.status.strip()[:24] or "Upcoming"):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tournament not found.")
        invalidate_site_data_cache()
        return {"updated": True}

    @app.delete("/api/admin/tournaments/{tournament_id}")
    async def admin_delete_tournament(tournament_id: str, request: Request) -> dict:
        store = get_store()
        require_admin(request, cfg)
        if not store.delete_tournament(tournament_id):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tournament not found.")
        invalidate_site_data_cache()
        return {"deleted": True}

    @app.post("/api/admin/blog", status_code=status.HTTP_201_CREATED)
    async def admin_create_blog(body: BlogPostCreateRequest, request: Request) -> dict:
        store = get_store()
        require_admin(request, cfg)
        title = body.title.strip()
        summary = body.summary.strip()
        if not title or not summary:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Title and summary are required.")
        post = store.create_blog_post(
            title=title[:120],
            category=body.category.strip()[:30] or "Community",
            summary=summary[:500],
            image_url=body.imageUrl.strip()[:200],
        )
        invalidate_site_data_cache()
        alert_summary: Optional[Dict[str, Any]] = None
        site_settings = store.get_site_settings()
        if bool(site_settings.get("newsletterAutoAlert", True)) and cfg.mail_enabled:
            try:
                subj, text_body = build_newsletter_blog_email_content(post)
                alert_summary = await _broadcast_newsletter_alert(store, subj, text_body)
            except Exception as exc:
                logger.warning("Blog newsletter alert failed: %s", exc)
        return {"post": post, "newsletterAlert": alert_summary}

    @app.delete("/api/admin/blog/{post_id}")
    async def admin_delete_blog(post_id: str, request: Request) -> dict:
        store = get_store()
        require_admin(request, cfg)
        if not store.delete_blog_post(post_id):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Blog post not found.")
        invalidate_site_data_cache()
        return {"deleted": True}

    def _clean_team_member_payload(body: TeamMemberCreateRequest) -> Dict[str, str]:
        name = body.name.strip()
        role = body.role.strip()
        if not name or not role:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Name and role are required.")
        photo_raw = body.photoUrl.strip()[:400]
        link_raw = body.linkUrl.strip()[:400]
        photo_clean = photo_raw if re.match(r"^(https?://|img/)", photo_raw, re.IGNORECASE) else ""
        link_clean = link_raw if re.match(r"^https?://", link_raw, re.IGNORECASE) else ""
        return {
            "name": name[:40],
            "role": role[:40],
            "division": body.division.strip()[:30],
            "bio": body.bio.strip()[:160],
            "icon": body.icon.strip()[:40] or "fas fa-gamepad",
            "photo_url": photo_clean,
            "link_url": link_clean,
        }

    @app.post("/api/admin/team", status_code=status.HTTP_201_CREATED)
    async def admin_create_team(body: TeamMemberCreateRequest, request: Request) -> dict:
        store = get_store()
        require_admin(request, cfg)
        cleaned = _clean_team_member_payload(body)
        member = store.create_team_member(**cleaned)
        invalidate_site_data_cache()
        return {"member": member}

    @app.patch("/api/admin/team/{member_id}")
    async def admin_update_team(member_id: str, body: TeamMemberCreateRequest, request: Request) -> dict:
        store = get_store()
        require_admin(request, cfg)
        cleaned = _clean_team_member_payload(body)
        member = store.update_team_member(member_id=member_id, **cleaned)
        if not member:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Team member not found.")
        invalidate_site_data_cache()
        return {"member": member}

    @app.delete("/api/admin/team/{member_id}")
    async def admin_delete_team(member_id: str, request: Request) -> dict:
        store = get_store()
        require_admin(request, cfg)
        if not store.delete_team_member(member_id):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Team member not found.")
        invalidate_site_data_cache()
        return {"deleted": True}

    @app.delete("/api/admin/messages/{msg_id}")
    async def admin_delete_message(msg_id: str, request: Request) -> dict:
        store = get_store()
        require_admin(request, cfg)
        deleted = store.delete_message(msg_id)
        if not deleted:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Message not found.")
        await manager.broadcast({"type": "delete", "id": str(msg_id)})
        return {"deleted": True, "id": str(msg_id)}

    @app.delete("/api/admin/messages")
    async def admin_clear_messages(request: Request) -> dict:
        store = get_store()
        require_admin(request, cfg)
        count = store.clear_messages()
        await manager.broadcast({"type": "clear"})
        return {"cleared": count}

    _OVERLAY_SCENE_KEYS = ("starting", "standings", "hud", "paused", "brb", "winner", "ended")

    def _clean_scene_toggles(raw: Any) -> Dict[str, bool]:
        source = raw if isinstance(raw, dict) else {}
        return {k: bool(source.get(k, True)) for k in _OVERLAY_SCENE_KEYS}

    def _clean_custom_links(raw: Any) -> List[Dict[str, Any]]:
        allowed_link_scenes = ("auto",) + _OVERLAY_SCENE_KEYS
        allowed_themes = ("", "transparent", "uec-stage", "cup-violet")
        cleaned: List[Dict[str, Any]] = []
        seen_ids = set()
        for item in (raw or [])[:24]:
            if isinstance(item, BaseModel):
                data = item.model_dump()
            elif isinstance(item, dict):
                data = item
            else:
                continue
            raw_id = re.sub(r"[^a-zA-Z0-9_-]", "", str(data.get("id") or ""))[:32]
            if not raw_id or raw_id in seen_ids:
                continue
            seen_ids.add(raw_id)
            label = str(data.get("label") or "Custom Link").strip()[:48] or "Custom Link"
            link_scene = str(data.get("scene") or "auto").strip().lower()
            if link_scene not in allowed_link_scenes:
                link_scene = "auto"
            link_theme = str(data.get("theme") or "").strip().lower()
            if link_theme not in allowed_themes:
                link_theme = ""
            cleaned.append(
                {
                    "id": raw_id,
                    "label": label,
                    "scene": link_scene,
                    "theme": link_theme,
                    "enabled": bool(data.get("enabled", True)),
                }
            )
        return cleaned

    def _resolve_overlay_payload(store: StoreType, overlay_key: str) -> Dict[str, Any]:
        key = (overlay_key or "default").strip() or "default"
        saved = store.get_overlay_state(key)
        saved["sceneToggles"] = _clean_scene_toggles(saved.get("sceneToggles"))
        saved["customLinks"] = _clean_custom_links(saved.get("customLinks"))
        if int(saved.get("updatedAt", 0) or 0) == 0 and key != "default":
            t = store.get_tournament(key)
            if t:
                regs = store.list_registrations(tournament_id=key, limit=64)
                approved = [r for r in regs if r.get("status") == "Approved"]
                rows = [
                    {
                        "teamName": str(r.get("teamName") or r.get("captainIgn") or "SQUAD"),
                        "kills": 0,
                        "placePts": 0,
                        "totalPts": 0,
                        "alive": 4,
                    }
                    for r in approved[:32]
                ]
                return {
                    **saved,
                    "tournamentId": str(t["id"]),
                    "title": str(t.get("title") or "ESPORTS CUP").upper(),
                    "game": str(t.get("game") or "BGMI"),
                    "matchLabel": str(t.get("schedule") or "LIVE MATCH"),
                    "rows": rows,
                }
        return saved

    @app.get("/api/overlay")
    async def get_default_overlay() -> dict:
        store = get_store()
        return {"overlay": _resolve_overlay_payload(store, "default")}

    @app.get("/api/overlay/{overlay_key}")
    async def get_tournament_overlay(overlay_key: str) -> dict:
        store = get_store()
        return {"overlay": _resolve_overlay_payload(store, overlay_key)}

    @app.put("/api/admin/overlay/{overlay_key}")
    async def admin_update_overlay(
        overlay_key: str, body: OverlayUpdateRequest, request: Request
    ) -> dict:
        store = get_store()
        require_admin(request, cfg)
        key = (overlay_key or "default").strip()[:64] or "default"
        scene_clean = body.scene.strip().lower()
        allowed_scenes = ("standings", "hud", "winner", "starting", "paused", "brb", "ended", "hidden")
        if scene_clean not in allowed_scenes:
            scene_clean = "standings"
        theme_clean = body.theme.strip().lower()
        if theme_clean not in ("transparent", "uec-stage", "cup-violet"):
            theme_clean = "transparent"

        clean_rows: List[Dict[str, Any]] = []
        for row in body.rows[:32]:
            name = (row.teamName or "").strip()[:48]
            if not name:
                continue
            kills = max(0, min(int(row.kills or 0), 999))
            place_pts = max(0, min(int(row.placePts or 0), 999))
            total_pts = (
                max(0, min(int(row.totalPts), 9999))
                if row.totalPts is not None
                else kills + place_pts
            )
            clean_rows.append(
                {
                    "teamName": name,
                    "kills": kills,
                    "placePts": place_pts,
                    "totalPts": total_pts,
                    "alive": max(0, min(int(row.alive if row.alive is not None else 4), 4)),
                }
            )
        clean_rows.sort(
            key=lambda x: (x["totalPts"], x["placePts"], x["kills"]),
            reverse=True,
        )

        countdown_secs = max(0, min(int(body.countdownSeconds or 0), 7200))
        if body.countdownEndsAt and int(body.countdownEndsAt) > 0:
            countdown_ends_at = int(body.countdownEndsAt)
        elif countdown_secs > 0:
            countdown_ends_at = int(time.time() * 1000) + (countdown_secs * 1000)
        else:
            countdown_ends_at = 0

        lt_dur = max(0, min(int(body.lowerThirdDurationSec or 0), 300))
        if body.lowerThirdExpiresAt and int(body.lowerThirdExpiresAt) > 0:
            lt_expires = int(body.lowerThirdExpiresAt)
        elif lt_dur > 0 and (body.lowerThirdText or "").strip():
            lt_expires = int(time.time() * 1000) + (lt_dur * 1000)
        else:
            lt_expires = 0

        saved = store.set_overlay_state(
            key,
            {
                "title": body.title.strip()[:60] or "ESPORTS CUP",
                "subtitle": body.subtitle.strip()[:40] or "STANDINGS",
                "matchLabel": body.matchLabel.strip()[:50],
                "game": body.game.strip()[:30] or "BGMI",
                "scene": scene_clean,
                "theme": theme_clean,
                "visible": bool(body.visible),
                "ticker": body.ticker.strip()[:180],
                "countdownSeconds": countdown_secs,
                "countdownEndsAt": countdown_ends_at,
                "sceneToggles": _clean_scene_toggles(body.sceneToggles),
                "customLinks": _clean_custom_links(body.customLinks),
                "lowerThirdTitle": (body.lowerThirdTitle or "").strip()[:32],
                "lowerThirdText": (body.lowerThirdText or "").strip()[:110],
                "lowerThirdExpiresAt": lt_expires,
                "rows": clean_rows,
            },
        )
        await overlay_manager.broadcast({"type": "overlay_update", "tournamentId": key, "overlay": saved})
        return {"overlay": saved}

    @app.post("/api/admin/overlay/{overlay_key}/sync-squads")
    async def admin_sync_overlay_squads(overlay_key: str, request: Request) -> dict:
        store = get_store()
        require_admin(request, cfg)
        key = (overlay_key or "default").strip()[:64] or "default"
        current = _resolve_overlay_payload(store, key)
        existing_rows = list(current.get("rows") or [])
        seen_names = {str(r.get("teamName") or "").strip().lower() for r in existing_rows}

        regs = store.list_registrations(tournament_id=None if key == "default" else key, limit=64)
        for reg in regs:
            if reg.get("status") != "Approved":
                continue
            tname = str(reg.get("teamName") or reg.get("captainIgn") or "").strip()[:48]
            if tname and tname.lower() not in seen_names:
                seen_names.add(tname.lower())
                existing_rows.append(
                    {"teamName": tname, "kills": 0, "placePts": 0, "totalPts": 0, "alive": 4}
                )

        existing_rows.sort(
            key=lambda x: (int(x.get("totalPts", 0) or 0), int(x.get("placePts", 0) or 0)),
            reverse=True,
        )
        t = store.get_tournament(key) if key != "default" else None
        saved = store.set_overlay_state(
            key,
            {
                "title": current.get("title") or (str(t["title"]).upper() if t else "ESPORTS CUP"),
                "subtitle": current.get("subtitle") or "STANDINGS",
                "matchLabel": current.get("matchLabel") or (str(t.get("schedule") or "") if t else "LIVE MATCH"),
                "game": current.get("game") or (str(t.get("game") or "BGMI") if t else "BGMI"),
                "scene": current.get("scene") or "standings",
                "theme": current.get("theme") or "transparent",
                "visible": bool(current.get("visible", False)),
                "ticker": current.get("ticker") or "UNITE ESPORTS COMMUNITY · WWW.UEC.PAGES.DEV",
                "countdownSeconds": int(current.get("countdownSeconds", 0) or 0),
                "countdownEndsAt": int(current.get("countdownEndsAt", 0) or 0),
                "sceneToggles": _clean_scene_toggles(current.get("sceneToggles")),
                "customLinks": _clean_custom_links(current.get("customLinks")),
                "lowerThirdTitle": str(current.get("lowerThirdTitle") or ""),
                "lowerThirdText": str(current.get("lowerThirdText") or ""),
                "lowerThirdExpiresAt": int(current.get("lowerThirdExpiresAt", 0) or 0),
                "rows": existing_rows[:32],
            },
        )
        await overlay_manager.broadcast({"type": "overlay_update", "tournamentId": key, "overlay": saved})
        return {"overlay": saved}

    @app.post("/api/admin/members/{uid}/ban")
    async def admin_ban_member(uid: str, body: BanMemberRequest, request: Request) -> dict:
        store = get_store()
        admin_user = require_admin(request, cfg)
        if uid == admin_user["uid"] and body.banned:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="You cannot ban yourself.")
        updated = store.set_member_banned(uid, body.banned)
        if not updated:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Member not found.")
        return {"uid": uid, "isBanned": body.banned}

    @app.websocket("/ws/chat")
    async def websocket_chat(websocket: WebSocket) -> None:
        await manager.connect(websocket)
        try:
            while True:
                await websocket.receive_text()
        except WebSocketDisconnect:
            manager.disconnect(websocket)
        except Exception:
            manager.disconnect(websocket)

    @app.websocket("/ws/overlay")
    async def websocket_overlay(websocket: WebSocket) -> None:
        await overlay_manager.connect(websocket)
        try:
            while True:
                await websocket.receive_text()
        except WebSocketDisconnect:
            overlay_manager.disconnect(websocket)
        except Exception:
            overlay_manager.disconnect(websocket)

    if cfg.serve_frontend and cfg.frontend_dir.is_dir():
        app.mount("/", StaticFiles(directory=str(cfg.frontend_dir), html=True), name="frontend")
    else:
        @app.get("/")
        async def api_root() -> dict:
            return {"service": "UEC Backend API", "status": "ok", "health": "/api/health"}

    return app


app = create_app()
