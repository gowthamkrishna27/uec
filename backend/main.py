import hashlib
import hmac
import logging
import re
import time
from contextlib import asynccontextmanager
from typing import Any, Dict, List, Optional, Tuple, Union

import anyio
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
    discordUrl: Optional[str] = None
    instagramUrl: Optional[str] = None
    youtubeUrl: Optional[str] = None
    chatEnabled: Optional[bool] = None
    announcement: Optional[str] = None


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
    state: Dict[str, Optional[StoreType]] = {"store": None}
    site_data_cache: Dict[str, Any] = {"payload": None, "expires_at": 0.0}
    SITE_DATA_CACHE_TTL_SECONDS = 20.0

    def invalidate_site_data_cache() -> None:
        site_data_cache["payload"] = None
        site_data_cache["expires_at"] = 0.0

    def get_store() -> StoreType:
        if state["store"] is None:
            state["store"] = create_store(cfg)
        return state["store"]

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        get_store()
        yield

    app = FastAPI(title="UEC Backend API", lifespan=lifespan)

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
        payload = {
            "settings": store.get_site_settings(),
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
        return {"registrations": store.list_user_registrations(user["uid"])}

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
        invalidate_site_data_cache()
        return {"registration": reg}

    # --- Admin APIs ---

    @app.get("/api/admin/overview")
    async def admin_overview(request: Request) -> dict:
        store = get_store()
        require_admin(request, cfg)
        return {
            "dbBackend": store.backend_name,
            "stats": store.get_stats(),
            "settings": store.get_site_settings(),
            "tournaments": store.list_tournaments(),
            "registrations": store.list_registrations(limit=250),
            "blog": store.list_blog_posts(),
            "team": store.list_team_members(),
            "members": store.list_members(),
            "messages": store.get_recent_messages(limit=100),
        }

    @app.put("/api/admin/settings")
    async def admin_update_settings(body: SiteSettingsUpdateRequest, request: Request) -> dict:
        store = get_store()
        require_admin(request, cfg)
        raw_updates: Dict[str, Any] = {
            k: v for k, v in body.model_dump().items() if v is not None
        }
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
        return {"tournament": item}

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
        if not store.update_registration_status(reg_id, status_clean):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Registration not found.")
        invalidate_site_data_cache()
        return {"updated": True, "status": status_clean}

    @app.delete("/api/admin/registrations/{reg_id}")
    async def admin_delete_registration(reg_id: str, request: Request) -> dict:
        store = get_store()
        require_admin(request, cfg)
        if not store.delete_registration(reg_id):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Registration not found.")
        invalidate_site_data_cache()
        return {"deleted": True}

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
        return {"post": post}

    @app.delete("/api/admin/blog/{post_id}")
    async def admin_delete_blog(post_id: str, request: Request) -> dict:
        store = get_store()
        require_admin(request, cfg)
        if not store.delete_blog_post(post_id):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Blog post not found.")
        invalidate_site_data_cache()
        return {"deleted": True}

    @app.post("/api/admin/team", status_code=status.HTTP_201_CREATED)
    async def admin_create_team(body: TeamMemberCreateRequest, request: Request) -> dict:
        store = get_store()
        require_admin(request, cfg)
        name = body.name.strip()
        role = body.role.strip()
        if not name or not role:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Name and role are required.")
        member = store.create_team_member(
            name=name[:40],
            role=role[:40],
            division=body.division.strip()[:30],
            bio=body.bio.strip()[:160],
            icon=body.icon.strip()[:40] or "fas fa-gamepad",
        )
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

    if cfg.serve_frontend and cfg.frontend_dir.is_dir():
        app.mount("/", StaticFiles(directory=str(cfg.frontend_dir), html=True), name="frontend")
    else:
        @app.get("/")
        async def api_root() -> dict:
            return {"service": "UEC Backend API", "status": "ok", "health": "/api/health"}

    return app


app = create_app()
