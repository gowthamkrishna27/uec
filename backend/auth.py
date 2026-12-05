import base64
import hashlib
import hmac
import json
import logging
import time
from typing import Any, Dict, Optional

import firebase_admin
from fastapi import HTTPException, Request, status
from firebase_admin import auth as firebase_auth
from firebase_admin import credentials
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token as google_id_token

from .config import Settings

logger = logging.getLogger("uec.auth")
_google_request = google_requests.Request()


def _b64_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def create_session_token(user: Dict[str, Any], secret: str, max_age: int) -> str:
    payload = {
        "uid": user["uid"],
        "name": user["name"],
        "email": user.get("email", ""),
        "photoURL": user.get("photoURL", ""),
        "exp": int(time.time()) + max_age,
    }
    payload_b64 = _b64_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    sig = hmac.new(secret.encode("utf-8"), payload_b64.encode("ascii"), hashlib.sha256).digest()
    return f"{payload_b64}.{_b64_encode(sig)}"


def verify_session_token(token: str, secret: str) -> Optional[Dict[str, Any]]:
    if not token or "." not in token:
        return None
    try:
        payload_b64, sig_b64 = token.split(".", 1)
        expected_sig = hmac.new(
            secret.encode("utf-8"), payload_b64.encode("ascii"), hashlib.sha256
        ).digest()
        provided_sig = _b64_decode(sig_b64)
        if not hmac.compare_digest(expected_sig, provided_sig):
            return None
        payload = json.loads(_b64_decode(payload_b64).decode("utf-8"))
        if int(payload.get("exp", 0)) < int(time.time()):
            return None
        return {
            "uid": payload["uid"],
            "name": payload["name"],
            "email": payload.get("email", ""),
            "photoURL": payload.get("photoURL", ""),
        }
    except Exception:
        return None


def is_admin_email(email: Optional[str], cfg: Settings) -> bool:
    return bool(email and email.strip().lower() in cfg.admin_emails)


def get_current_user(request: Request, cfg: Settings) -> Optional[Dict[str, Any]]:
    token = request.cookies.get(cfg.session_cookie_name)
    if not token:
        auth_header = request.headers.get("Authorization", "")
        if auth_header.startswith("Bearer "):
            token = auth_header[7:].strip()
    if not token:
        return None
    user = verify_session_token(token, cfg.session_secret)
    if not user:
        return None
    user["isAdmin"] = is_admin_email(user.get("email"), cfg)
    return user


def require_admin(request: Request, cfg: Settings) -> Dict[str, Any]:
    user = get_current_user(request, cfg)
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Sign in required.")
    if not user.get("isAdmin"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required.")
    return user


def _format_ign(raw_name: Optional[str], email: Optional[str]) -> str:
    candidate = (raw_name or "").strip()
    if not candidate and email:
        candidate = email.split("@", 1)[0].strip()
    return (candidate or "UEC Member")[:24]


def get_firebase_app(cfg: Settings) -> firebase_admin.App:
    app_name = f"uec_{cfg.firebase_project_id or 'default'}"
    try:
        return firebase_admin.get_app(app_name)
    except ValueError:
        pass

    options = {"projectId": cfg.firebase_project_id} if cfg.firebase_project_id else None
    if cfg.firebase_service_account_json:
        cred = credentials.Certificate(json.loads(cfg.firebase_service_account_json))
        return firebase_admin.initialize_app(cred, options=options, name=app_name)
    if cfg.firebase_service_account_path.is_file():
        cred = credentials.Certificate(str(cfg.firebase_service_account_path))
        return firebase_admin.initialize_app(cred, options=options, name=app_name)
    if cfg.firebase_project_id:
        return firebase_admin.initialize_app(options=options, name=app_name)

    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="Firebase is not configured on the backend.",
    )


def verify_firebase_id_token(id_token: str, cfg: Settings) -> Dict[str, Any]:
    if not id_token:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Missing Firebase ID token.")
    if not cfg.firebase_enabled and not cfg.firebase_service_account_json and not cfg.firebase_service_account_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Firebase is not configured on the backend.",
        )

    has_service_account = bool(cfg.firebase_service_account_json or cfg.firebase_service_account_path.is_file())
    try:
        if has_service_account:
            fb_app = get_firebase_app(cfg)
            decoded = firebase_auth.verify_id_token(id_token, app=fb_app, clock_skew_seconds=60)
        else:
            decoded = google_id_token.verify_firebase_token(
                id_token,
                _google_request,
                audience=cfg.firebase_project_id,
                clock_skew_in_seconds=60,
            )
    except Exception as exc:
        logger.warning("Firebase ID token verification failed (%s): %s", type(exc).__name__, exc)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid or expired Firebase ID token ({type(exc).__name__}: {exc}).",
        ) from exc

    uid = str(decoded.get("uid") or decoded.get("user_id") or decoded.get("sub") or "").strip()
    if not uid:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Firebase token missing uid.")

    email = str(decoded.get("email") or "").strip().lower()
    if email and decoded.get("email_verified") is False:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Google email not verified.")

    return {
        "uid": uid,
        "name": _format_ign(decoded.get("name"), email),
        "email": email,
        "photoURL": str(decoded.get("picture") or ""),
        "isAdmin": is_admin_email(email, cfg),
    }
