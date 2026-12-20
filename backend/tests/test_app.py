import sqlite3
from pathlib import Path

import httpx
import pytest

from backend import main as main_module
from backend.config import Settings
from backend.db import SQLiteStore
from backend.firestore_store import FirestoreStore


def _make_settings(tmp_path: Path, project_id: str = "uec-test-project") -> Settings:
    cfg = Settings()
    cfg.firebase_api_key = "test-api-key"
    cfg.firebase_auth_domain = f"{project_id}.firebaseapp.com"
    cfg.firebase_project_id = project_id
    cfg.firebase_app_id = "1:12345:web:abcdef"
    cfg.admin_emails = {"admin@uec.gg"}
    cfg.session_secret = "test-secret-key-for-uec-pytest"
    cfg.db_backend = "sqlite"
    cfg.db_path = tmp_path / "test_uec.db"
    cfg.razorpay_key_id = ""
    cfg.razorpay_key_secret = ""
    return cfg


def test_razorpay_null_env_placeholders_ignored(monkeypatch) -> None:
    monkeypatch.setenv("UEC_RAZORPAY_KEY_ID", "null")
    monkeypatch.setenv("RAZORPAY_KEY_ID", "rzp_test_fallback")
    monkeypatch.setenv("UEC_RAZORPAY_KEY_SECRET", "None")
    monkeypatch.setenv("RAZORPAY_KEY_SECRET", "")
    s_null = Settings()
    assert s_null.razorpay_key_id == "rzp_test_fallback"
    assert s_null.razorpay_key_secret == ""
    assert s_null.razorpay_enabled is False

    monkeypatch.setenv("UEC_RAZORPAY_KEY_SECRET", "sec_live_123")
    s_ok = Settings()
    assert s_ok.razorpay_enabled is True


def test_store_interfaces_match() -> None:
    required_methods = [
        "init",
        "upsert_member",
        "is_member_banned",
        "list_members",
        "set_member_banned",
        "insert_message",
        "get_recent_messages",
        "delete_message",
        "clear_messages",
        "get_site_settings",
        "update_site_settings",
        "list_tournaments",
        "get_tournament",
        "create_tournament",
        "update_tournament_status",
        "delete_tournament",
        "reserve_slot_hold",
        "release_slot_hold",
        "get_user_registration",
        "create_registration",
        "list_user_registrations",
        "list_registrations",
        "update_registration_status",
        "delete_registration",
        "list_blog_posts",
        "create_blog_post",
        "delete_blog_post",
        "list_team_members",
        "create_team_member",
        "update_team_member",
        "delete_team_member",
        "get_overlay_state",
        "set_overlay_state",
        "subscribe_newsletter",
        "list_newsletter_subscribers",
        "delete_newsletter_subscriber",
        "get_stats",
    ]
    for name in required_methods:
        assert callable(getattr(SQLiteStore, name))
        assert callable(getattr(FirestoreStore, name))


@pytest.mark.asyncio
async def test_health_config_and_static_routes(tmp_path: Path) -> None:
    app = main_module.create_app(_make_settings(tmp_path))
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        health = await client.get("/api/health")
        assert health.status_code == 200
        assert health.json() == {"status": "ok", "dbBackend": "sqlite"}

        site_data = await client.get("/api/site-data")
        assert site_data.status_code == 200
        payload = site_data.json()
        assert payload["settings"]["heroTitle"] == "PLAY. COMPETE. UNITE."
        assert len(payload["team"]) == 4

        home = await client.get("/")
        assert home.status_code == 200
        assert "UNITE ESPORTS COMMUNITY" in home.text


@pytest.mark.asyncio
async def test_firebase_auth_cms_and_admin_moderation(tmp_path: Path, monkeypatch) -> None:
    fake_users = {
        "member-token": {
            "uid": "uid_member_1",
            "name": "PlayerOne",
            "email": "player@uec.gg",
            "photoURL": "",
            "isAdmin": False,
        },
        "admin-token": {
            "uid": "uid_admin_1",
            "name": "AdminLead",
            "email": "admin@uec.gg",
            "photoURL": "",
            "isAdmin": True,
        },
    }

    def fake_verify_firebase_id_token(id_token: str, cfg: Settings):
        assert id_token in fake_users
        return dict(fake_users[id_token])

    monkeypatch.setattr(main_module, "verify_firebase_id_token", fake_verify_firebase_id_token)
    cfg = _make_settings(tmp_path)
    app = main_module.create_app(cfg)
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as member_client:
        login = await member_client.post("/api/auth/firebase", json={"id_token": "member-token"})
        assert login.status_code == 200
        assert (await member_client.get("/api/admin/overview")).status_code == 403

        sent = await member_client.post("/api/chat/messages", json={"text": "BGMI scrims tonight?"})
        assert sent.status_code == 201
        msg_id = sent.json()["message"]["id"]

    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as admin_client:
        assert (await admin_client.post("/api/auth/firebase", json={"id_token": "admin-token"})).status_code == 200

        upd = await admin_client.put(
            "/api/admin/settings",
            json={"announcement": "Finals this Sunday!", "chatEnabled": False},
        )
        assert upd.status_code == 200
        assert upd.json()["settings"]["announcement"] == "Finals this Sunday!"

        t_res = await admin_client.post(
            "/api/admin/tournaments",
            json={"title": "UEC Cup", "game": "BGMI", "schedule": "Sun 6 PM", "status": "Open"},
        )
        assert t_res.status_code == 201
        b_res = await admin_client.post(
            "/api/admin/blog",
            json={"title": "Season 1", "category": "BGMI", "summary": "Registration is open."},
        )
        assert b_res.status_code == 201
        tm_res = await admin_client.post(
            "/api/admin/team",
            json={
                "name": "CaptainX",
                "role": "IGL",
                "bio": "Leads BGMI squad",
                "photoUrl": "https://cdn.example.com/capx.png",
                "linkUrl": "https://instagram.com/captainx",
            },
        )
        assert tm_res.status_code == 201
        assert tm_res.json()["member"]["photoUrl"] == "https://cdn.example.com/capx.png"
        assert tm_res.json()["member"]["linkUrl"] == "https://instagram.com/captainx"
        tm_id = tm_res.json()["member"]["id"]

        tm_upd = await admin_client.patch(
            f"/api/admin/team/{tm_id}",
            json={
                "name": "CaptainX Pro",
                "role": "Founder & IGL",
                "bio": "Leads UEC Core",
                "photoUrl": "https://cdn.example.com/capx-new.png",
                "linkUrl": "https://instagram.com/captainx_pro",
            },
        )
        assert tm_upd.status_code == 200
        assert tm_upd.json()["member"]["name"] == "CaptainX Pro"
        assert tm_upd.json()["member"]["role"] == "Founder & IGL"
        assert tm_upd.json()["member"]["photoUrl"] == "https://cdn.example.com/capx-new.png"
        assert (await admin_client.patch("/api/admin/team/999999", json={"name": "X", "role": "Y"})).status_code == 404

        assert (await admin_client.delete(f"/api/admin/messages/{msg_id}")).status_code == 200
        assert (await admin_client.post("/api/admin/members/uid_member_1/ban", json={"banned": True})).status_code == 200

        site_after = (await admin_client.get("/api/site-data")).json()
        assert len(site_after["tournaments"]) == 1
        assert len(site_after["blog"]) == 1
        assert len(site_after["team"]) == 5
        assert site_after["team"][-1]["name"] == "CaptainX Pro"
        assert site_after["team"][-1]["linkUrl"] == "https://instagram.com/captainx_pro"

        # Deleting all team members keeps DB empty even after re-init (no resurrection of defaults)
        for m in site_after["team"]:
            assert (await admin_client.delete(f"/api/admin/team/{m['id']}")).status_code == 200
        re_store = SQLiteStore(cfg.db_path)
        re_store.init()
        assert re_store.list_team_members() == []

    with sqlite3.connect(str(cfg.db_path)) as conn:
        row = conn.execute("SELECT is_banned FROM members WHERE uid = ?", ("uid_member_1",)).fetchone()
        assert row == (1,)


@pytest.mark.asyncio
async def test_api_only_mode_and_bearer_auth(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(
        main_module,
        "verify_firebase_id_token",
        lambda id_token, cfg: {
            "uid": "uid_api_1",
            "name": "ApiPlayer",
            "email": "player@uec.gg",
            "photoURL": "",
            "isAdmin": False,
        },
    )
    cfg = _make_settings(tmp_path)
    cfg.serve_frontend = False
    app = main_module.create_app(cfg)
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        root = await client.get("/")
        assert root.status_code == 200
        assert root.json() == {"service": "UEC Backend API", "status": "ok", "health": "/api/health"}

        login = await client.post("/api/auth/firebase", json={"id_token": "tok"})
        assert login.status_code == 200
        token = login.json()["sessionToken"]
        assert token

    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as bearer_client:
        me = await bearer_client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert me.status_code == 200
        assert me.json()["authenticated"] is True
        assert me.json()["user"]["uid"] == "uid_api_1"


def test_render_env_defaults(monkeypatch) -> None:
    monkeypatch.delenv("UEC_SERVE_FRONTEND", raising=False)
    monkeypatch.delenv("UEC_COOKIE_SECURE", raising=False)
    monkeypatch.delenv("UEC_COOKIE_SAMESITE", raising=False)
    monkeypatch.setenv("RENDER", "true")
    cfg = Settings()
    assert cfg.serve_frontend is False
    assert cfg.cookie_secure is True
    assert cfg.cookie_samesite == "none"
    assert "https://uec.pages.dev" in cfg.allow_origins

    monkeypatch.setenv("UEC_SERVE_FRONTEND", "true")
    assert Settings().serve_frontend is True


@pytest.mark.asyncio
async def test_cors_allows_uec_pages(tmp_path: Path) -> None:
    app = main_module.create_app(_make_settings(tmp_path))
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        res = await client.get("/api/health", headers={"Origin": "https://uec.pages.dev"})
        assert res.status_code == 200
        assert res.headers.get("access-control-allow-origin") == "https://uec.pages.dev"
        assert res.headers.get("access-control-allow-credentials") == "true"

        preview = await client.get("/api/health", headers={"Origin": "https://abc123.uec.pages.dev"})
        assert preview.status_code == 200
        assert preview.headers.get("access-control-allow-origin") == "https://abc123.uec.pages.dev"


@pytest.mark.asyncio
async def test_tournament_registration_flow(tmp_path: Path, monkeypatch) -> None:
    fake_users = {
        "p1": {"uid": "uid_p1", "name": "Alpha", "email": "alpha@uec.gg", "photoURL": "", "isAdmin": False},
        "p2": {"uid": "uid_p2", "name": "Bravo", "email": "bravo@uec.gg", "photoURL": "", "isAdmin": False},
        "adm": {"uid": "uid_adm", "name": "Admin", "email": "admin@uec.gg", "photoURL": "", "isAdmin": True},
    }
    monkeypatch.setattr(main_module, "verify_firebase_id_token", lambda tok, cfg: dict(fake_users[tok]))

    app = main_module.create_app(_make_settings(tmp_path))
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as adm, \
        httpx.AsyncClient(transport=transport, base_url="http://testserver") as c1, \
        httpx.AsyncClient(transport=transport, base_url="http://testserver") as c2:
        assert (await adm.post("/api/auth/firebase", json={"id_token": "adm"})).status_code == 200
        assert (await c1.post("/api/auth/firebase", json={"id_token": "p1"})).status_code == 200

        t_res = await adm.post(
            "/api/admin/tournaments",
            json={
                "title": "UEC Scrims",
                "game": "BGMI",
                "schedule": "Sun 7 PM IST",
                "entryFee": "₹50 / Squad",
                "qrCodeUrl": "img/qr.png",
                "status": "Upcoming",
                "maxSlots": 1,
            },
        )
        assert t_res.status_code == 201
        tid = t_res.json()["tournament"]["id"]
        assert t_res.json()["tournament"]["entryFee"] == "₹50 / Squad"
        assert t_res.json()["tournament"]["qrCodeUrl"] == "img/qr.png"

        reg_payload = {
            "teamName": "Team Alpha",
            "captainIgn": "AlphaIGL",
            "inGameId": "555111222",
            "squadPlayers": "P2, P3, P4",
            "contact": "9876543210",
            "paymentRef": "UTR123456789",
        }
        assert (await c2.post(f"/api/tournaments/{tid}/register", json=reg_payload)).status_code == 401
        assert (await c1.post(f"/api/tournaments/{tid}/register", json=reg_payload)).status_code == 400

        assert (await adm.patch(f"/api/admin/tournaments/{tid}", json={"status": "Open"})).status_code == 200
        created = await c1.post(f"/api/tournaments/{tid}/register", json=reg_payload)
        assert created.status_code == 201
        reg_id = created.json()["registration"]["id"]
        assert created.json()["registration"]["status"] == "Pending"
        assert created.json()["registration"]["paymentRef"] == "UTR123456789"

        # Duplicate registration rejected
        assert (await c1.post(f"/api/tournaments/{tid}/register", json=reg_payload)).status_code == 409

        # Slot limit enforced
        assert (await c2.post("/api/auth/firebase", json={"id_token": "p2"})).status_code == 200
        assert (await c2.post(f"/api/tournaments/{tid}/register", json={**reg_payload, "teamName": "Team Bravo"})).status_code == 409

        # Rejecting Team Alpha frees the 1 slot
        assert (await adm.patch(f"/api/admin/registrations/{reg_id}", json={"status": "Rejected"})).status_code == 200
        created2 = await c2.post(f"/api/tournaments/{tid}/register", json={**reg_payload, "teamName": "Team Bravo"})
        assert created2.status_code == 201
        reg2_id = created2.json()["registration"]["id"]

        assert (await adm.patch(f"/api/admin/registrations/{reg2_id}", json={"status": "Approved"})).status_code == 200
        my_regs = await c2.get("/api/tournaments/my-registrations")
        assert my_regs.status_code == 200
        assert my_regs.json()["registrations"][0]["status"] == "Approved"

        ov = (await adm.get("/api/admin/overview")).json()
        assert ov["stats"]["registrationsCount"] == 2
        assert ov["tournaments"][0]["registrationCount"] == 1

        # Deleting tournament cascades registrations
        assert (await adm.delete(f"/api/admin/tournaments/{tid}")).status_code == 200
        ov_after = (await adm.get("/api/admin/overview")).json()
        assert ov_after["stats"]["registrationsCount"] == 0


@pytest.mark.asyncio
async def test_razorpay_tournament_payment_flow(tmp_path: Path, monkeypatch) -> None:
    import hashlib
    import hmac

    assert main_module.parse_entry_fee_paise("") == 0
    assert main_module.parse_entry_fee_paise("Free Entry") == 0
    assert main_module.parse_entry_fee_paise("₹50 / Squad") == 5000
    assert main_module.parse_entry_fee_paise("199.50") == 19950

    fake_users = {
        "p1": {"uid": "uid_pay_1", "name": "PayPlayer", "email": "pay@uec.gg", "photoURL": "", "isAdmin": False},
        "adm": {"uid": "uid_adm", "name": "Admin", "email": "admin@uec.gg", "photoURL": "", "isAdmin": True},
    }
    monkeypatch.setattr(main_module, "verify_firebase_id_token", lambda tok, cfg: dict(fake_users[tok]))

    created_orders = {}

    async def fake_create_order(
        amount_paise: int, receipt: str, notes: dict, cfg: Settings, currency: str = "INR"
    ):
        order = {"id": "order_rzp_123", "amount": amount_paise, "currency": currency, "notes": notes}
        created_orders[order["id"]] = order
        return order

    async def fake_fetch_order(order_id: str, cfg: Settings):
        return created_orders[order_id]

    monkeypatch.setattr(main_module, "create_razorpay_order", fake_create_order)
    monkeypatch.setattr(main_module, "fetch_razorpay_order", fake_fetch_order)

    cfg = _make_settings(tmp_path)
    cfg.razorpay_key_id = "rzp_test_key123"
    cfg.razorpay_key_secret = "rzp_test_secret_abc"
    app = main_module.create_app(cfg)
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as adm, \
        httpx.AsyncClient(transport=transport, base_url="http://testserver") as p1:
        public_cfg = (await p1.get("/api/config")).json()
        assert public_cfg["razorpayEnabled"] is True
        assert public_cfg["razorpayKeyId"] == "rzp_test_key123"
        assert "rzp_test_secret_abc" not in str(public_cfg)

        assert (await adm.post("/api/auth/firebase", json={"id_token": "adm"})).status_code == 200
        assert (await p1.post("/api/auth/firebase", json={"id_token": "p1"})).status_code == 200

        t_res = await adm.post(
            "/api/admin/tournaments",
            json={"title": "UEC Paid Cup", "game": "BGMI", "entryFee": "₹50 / Squad", "status": "Open"},
        )
        assert t_res.status_code == 201
        tid = t_res.json()["tournament"]["id"]

        base_payload = {
            "teamName": "Paid Squad",
            "captainIgn": "PayCap",
            "inGameId": "511223344",
            "contact": "9876543210",
        }

        # Direct register without Razorpay payment blocked with 402
        assert (await p1.post(f"/api/tournaments/{tid}/register", json=base_payload)).status_code == 402

        order_res = await p1.post(f"/api/tournaments/{tid}/razorpay-order", json=base_payload)
        assert order_res.status_code == 200
        order_data = order_res.json()
        assert order_data["orderId"] == "order_rzp_123"
        assert order_data["amountPaise"] == 5000

        # Invalid signature rejected
        bad_reg = await p1.post(
            f"/api/tournaments/{tid}/register",
            json={
                **base_payload,
                "razorpayOrderId": "order_rzp_123",
                "razorpayPaymentId": "pay_rzp_999",
                "razorpaySignature": "bad_sig",
            },
        )
        assert bad_reg.status_code == 400

        valid_sig = hmac.new(
            cfg.razorpay_key_secret.encode("utf-8"),
            b"order_rzp_123|pay_rzp_999",
            hashlib.sha256,
        ).hexdigest()

        good_reg = await p1.post(
            f"/api/tournaments/{tid}/register",
            json={
                **base_payload,
                "razorpayOrderId": "order_rzp_123",
                "razorpayPaymentId": "pay_rzp_999",
                "razorpaySignature": valid_sig,
            },
        )
        assert good_reg.status_code == 201
        reg = good_reg.json()["registration"]
        assert reg["paymentStatus"] == "Paid"
        assert reg["status"] == "Approved"
        assert reg["razorpayPaymentId"] == "pay_rzp_999"
        assert reg["amountPaise"] == 5000

        # Non-admin status mutation remains forbidden
        assert (await p1.patch(f"/api/admin/registrations/{reg['id']}", json={"status": "Pending"})).status_code == 403

        # Standard /api/create-order & /api/verify-payment endpoints
        assert (await p1.post("/api/create-order", json={"amount": 50})).status_code == 400
        std_order = await p1.post("/api/create-order", json={"amount": 5000, "currency": "INR", "receipt": "rcpt_1"})
        assert std_order.status_code == 200
        assert std_order.json()["order_id"] == "order_rzp_123"
        assert std_order.json()["amount"] == 5000

        assert (await p1.post("/api/verify-payment", json={"razorpay_order_id": "order_rzp_123"})).status_code == 400
        assert (
            await p1.post(
                "/api/verify-payment",
                json={
                    "razorpay_order_id": "order_rzp_123",
                    "razorpay_payment_id": "pay_rzp_999",
                    "razorpay_signature": "wrong",
                },
            )
        ).status_code == 400

        verified = await p1.post(
            "/api/verify-payment",
            json={
                "razorpay_order_id": "order_rzp_123",
                "razorpay_payment_id": "pay_rzp_999",
                "razorpay_signature": valid_sig,
            },
        )
        assert verified.status_code == 200
        assert verified.json()["verified"] is True

    # Missing Razorpay credentials returns 401 on /api/create-order
    monkeypatch.undo()
    unconfigured_cfg = _make_settings(tmp_path)
    unconfigured_app = main_module.create_app(unconfigured_cfg)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=unconfigured_app), base_url="http://testserver"
    ) as client:
        assert (await client.post("/api/create-order", json={"amount": 5000})).status_code == 401


def test_verify_firebase_token_without_service_account(tmp_path: Path, monkeypatch) -> None:
    from backend import auth as auth_module

    cfg = _make_settings(tmp_path)
    cfg.firebase_service_account_json = ""
    cfg.firebase_service_account_path = tmp_path / "missing.json"

    monkeypatch.setattr(
        auth_module.google_id_token,
        "verify_firebase_token",
        lambda token, req, audience=None, clock_skew_in_seconds=0: {
            "sub": "uid_public_1",
            "name": "PublicUser",
            "email": "admin@uec.gg",
            "email_verified": True,
            "picture": "https://example.com/p.png",
        }
        if token == "pub-tok" and audience == "uec-test-project" and clock_skew_in_seconds == 60
        else (_ for _ in ()).throw(ValueError("bad token")),
    )
    user = auth_module.verify_firebase_id_token("pub-tok", cfg)
    assert user["uid"] == "uid_public_1"
    assert user["isAdmin"] is True


@pytest.mark.asyncio
async def test_slot_hold_and_concurrent_last_slot(tmp_path: Path, monkeypatch) -> None:
    import asyncio
    import hashlib
    import hmac

    fake_users = {
        "p1": {"uid": "uid_h1", "name": "HolderOne", "email": "h1@uec.gg", "photoURL": "", "isAdmin": False},
        "p2": {"uid": "uid_h2", "name": "HolderTwo", "email": "h2@uec.gg", "photoURL": "", "isAdmin": False},
        "adm": {"uid": "uid_adm", "name": "Admin", "email": "admin@uec.gg", "photoURL": "", "isAdmin": True},
    }
    monkeypatch.setattr(main_module, "verify_firebase_id_token", lambda tok, cfg: dict(fake_users[tok]))

    created_orders = {}

    async def fake_create_order(
        amount_paise: int, receipt: str, notes: dict, cfg: Settings, currency: str = "INR"
    ):
        oid = f"order_{notes['uid']}"
        order = {"id": oid, "amount": amount_paise, "currency": currency, "notes": notes}
        created_orders[oid] = order
        return order

    async def fake_fetch_order(order_id: str, cfg: Settings):
        return created_orders[order_id]

    monkeypatch.setattr(main_module, "create_razorpay_order", fake_create_order)
    monkeypatch.setattr(main_module, "fetch_razorpay_order", fake_fetch_order)

    cfg = _make_settings(tmp_path)
    cfg.razorpay_key_id = "rzp_test_key"
    cfg.razorpay_key_secret = "rzp_test_sec"
    app = main_module.create_app(cfg)
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as adm, \
        httpx.AsyncClient(transport=transport, base_url="http://testserver") as c1, \
        httpx.AsyncClient(transport=transport, base_url="http://testserver") as c2:
        assert (await adm.post("/api/auth/firebase", json={"id_token": "adm"})).status_code == 200
        assert (await c1.post("/api/auth/firebase", json={"id_token": "p1"})).status_code == 200
        assert (await c2.post("/api/auth/firebase", json={"id_token": "p2"})).status_code == 200

        t_res = await adm.post(
            "/api/admin/tournaments",
            json={"title": "Last Slot Cup", "game": "BGMI", "entryFee": "₹30", "status": "Open", "maxSlots": 1},
        )
        tid = t_res.json()["tournament"]["id"]

        p1_body = {"teamName": "Squad 1", "captainIgn": "Cap1", "inGameId": "111", "contact": "900001"}
        p2_body = {"teamName": "Squad 2", "captainIgn": "Cap2", "inGameId": "222", "contact": "900002"}

        # Simultaneous razorpay-order race for 1 last slot: strictly 1 succeeds (200), 1 blocked (409)
        r1, r2 = await asyncio.gather(
            c1.post(f"/api/tournaments/{tid}/razorpay-order", json=p1_body),
            c2.post(f"/api/tournaments/{tid}/razorpay-order", json=p2_body),
        )
        statuses = sorted([r1.status_code, r2.status_code])
        assert statuses == [200, 409]

        holder_client, holder_uid, holder_body, other_client, other_body = (
            (c1, "uid_h1", p1_body, c2, p2_body)
            if r1.status_code == 200
            else (c2, "uid_h2", p2_body, c1, p1_body)
        )

        site_mid = (await adm.get("/api/site-data")).json()["tournaments"][0]
        assert site_mid["registrationCount"] == 0
        assert site_mid["reservedCount"] == 1

        # Cancelling checkout immediately releases hold so the other squad can reserve & pay
        assert (await holder_client.delete(f"/api/tournaments/{tid}/razorpay-hold")).status_code == 200
        site_released = (await adm.get("/api/site-data")).json()["tournaments"][0]
        assert site_released["reservedCount"] == 0

        ord2 = await other_client.post(f"/api/tournaments/{tid}/razorpay-order", json=other_body)
        assert ord2.status_code == 200
        oid2 = ord2.json()["orderId"]
        sig2 = hmac.new(
            cfg.razorpay_key_secret.encode("utf-8"),
            f"{oid2}|pay_winner".encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        reg2 = await other_client.post(
            f"/api/tournaments/{tid}/register",
            json={**other_body, "razorpayOrderId": oid2, "razorpayPaymentId": "pay_winner", "razorpaySignature": sig2},
        )
        assert reg2.status_code == 201
        assert (await holder_client.post(f"/api/tournaments/{tid}/razorpay-order", json=holder_body)).status_code == 409


@pytest.mark.asyncio
async def test_site_data_cache_headers_and_invalidation(tmp_path: Path, monkeypatch) -> None:
    def fake_verify(token: str, cfg: Settings) -> dict:
        return {"uid": "uid_admin", "name": "Admin", "email": "admin@uec.gg", "role": "admin"}

    monkeypatch.setattr(main_module, "verify_firebase_id_token", fake_verify)
    cfg = _make_settings(tmp_path)
    app = main_module.create_app(cfg)
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        cfg_res = await client.get("/api/config")
        assert cfg_res.status_code == 200
        assert "max-age=300" in cfg_res.headers.get("cache-control", "")

        site_res1 = await client.get("/api/site-data", headers={"Accept-Encoding": "gzip"})
        assert site_res1.status_code == 200
        assert site_res1.headers.get("cache-control") == "no-cache"
        assert site_res1.headers.get("content-encoding") == "gzip"

        assert (await client.post("/api/auth/firebase", json={"id_token": "adm"})).status_code == 200
        upd = await client.put("/api/admin/settings", json={"announcement": "Fast Mode Active"})
        assert upd.status_code == 200

        site_res2 = await client.get("/api/site-data")
        assert site_res2.status_code == 200
        assert site_res2.json()["settings"]["announcement"] == "Fast Mode Active"

        bad_popup = await client.put(
            "/api/admin/settings",
            json={"announcementPopupEnabled": True, "announcementPopupImageUrl": "javascript:alert(1)"},
        )
        assert bad_popup.status_code == 422

        popup_res = await client.put(
            "/api/admin/settings",
            json={
                "announcementPopupEnabled": True,
                "announcementPopupTitle": "Campus Finals",
                "announcementPopupMessage": "Registrations close Friday.",
                "announcementPopupImageUrl": "https://cdn.example.com/finals.png",
                "announcementPopupButtonText": "Register Now",
                "announcementPopupButtonUrl": "tournaments.html",
            },
        )
        assert popup_res.status_code == 200
        site_res3 = await client.get("/api/site-data")
        assert site_res3.status_code == 200
        popup_cfg = site_res3.json()["settings"]
        assert popup_cfg["announcementPopupEnabled"] is True
        assert popup_cfg["announcementPopupImageUrl"] == "https://cdn.example.com/finals.png"
        assert popup_cfg["announcementPopupTitle"] == "Campus Finals"
        assert popup_cfg["announcementPopupButtonUrl"] == "tournaments.html"


@pytest.mark.asyncio
async def test_room_credentials_schedule_whatsapp_and_post_release_verification(
    tmp_path: Path, monkeypatch
) -> None:
    import hashlib
    import hmac
    import sqlite3
    import time

    def fake_verify(token: str, cfg: Settings) -> dict:
        if token == "adm":
            return {"uid": "uid_admin", "name": "Admin", "email": "admin@uec.gg", "role": "admin"}
        return {"uid": f"uid_{token}", "name": f"Player {token}", "email": f"{token}@uec.gg", "role": "member"}

    monkeypatch.setattr(main_module, "verify_firebase_id_token", fake_verify)

    created_orders = {}

    async def fake_create_order(amount_paise: int, receipt: str, notes: dict, cfg: Settings, currency: str = "INR"):
        oid = f"order_{notes['uid']}"
        order = {"id": oid, "amount": amount_paise, "currency": currency, "notes": notes}
        created_orders[oid] = order
        return order

    async def fake_fetch_order(order_id: str, cfg: Settings):
        return created_orders[order_id]

    sent_whatsapp = []

    async def fake_send_whatsapp(to_phone, tournament, registration, room_id, room_password, cfg, http_client=None):
        sent_whatsapp.append({
            "to": to_phone,
            "regId": registration["id"],
            "teamName": registration["teamName"],
            "roomId": room_id,
            "roomPassword": room_password,
        })
        return {"ok": True, "provider": "meta", "statusCode": 200}

    monkeypatch.setattr(main_module, "create_razorpay_order", fake_create_order)
    monkeypatch.setattr(main_module, "fetch_razorpay_order", fake_fetch_order)
    monkeypatch.setattr(main_module, "send_whatsapp_room_message", fake_send_whatsapp)

    cfg = _make_settings(tmp_path)
    cfg.razorpay_key_id = "rzp_test_key"
    cfg.razorpay_key_secret = "rzp_test_sec"
    cfg.whatsapp_access_token = "wa_test_token"
    cfg.whatsapp_phone_number_id = "123456789"
    app = main_module.create_app(cfg)
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as adm, \
        httpx.AsyncClient(transport=transport, base_url="http://testserver") as p1, \
        httpx.AsyncClient(transport=transport, base_url="http://testserver") as p2, \
        httpx.AsyncClient(transport=transport, base_url="http://testserver") as p3:
        for client, tok in ((adm, "adm"), (p1, "p1"), (p2, "p2"), (p3, "p3")):
            assert (await client.post("/api/auth/firebase", json={"id_token": tok})).status_code == 200

        # Create Paid Tournament + Free Pending Tournament? Even simpler: 1 Paid tournament and 1 Free tournament
        paid_res = await adm.post(
            "/api/admin/tournaments",
            json={"title": "Room Cup", "game": "BGMI", "entryFee": "₹50", "status": "Open", "maxSlots": 10},
        )
        paid_tid = paid_res.json()["tournament"]["id"]

        free_res = await adm.post(
            "/api/admin/tournaments",
            json={"title": "Free Room Scrim", "game": "Free Fire MAX", "entryFee": "Free", "status": "Open", "maxSlots": 10},
        )
        free_tid = free_res.json()["tournament"]["id"]

        # P1 completes paid Razorpay registration BEFORE release (Approved directly)
        p1_body = {"teamName": "Alpha", "captainIgn": "CapA", "inGameId": "111", "contact": "9876543210"}
        o1 = (await p1.post(f"/api/tournaments/{paid_tid}/razorpay-order", json=p1_body)).json()["orderId"]
        s1 = hmac.new(cfg.razorpay_key_secret.encode("utf-8"), f"{o1}|pay_1".encode("utf-8"), hashlib.sha256).hexdigest()
        p1_reg_res = await p1.post(
            f"/api/tournaments/{paid_tid}/register",
            json={**p1_body, "razorpayOrderId": o1, "razorpayPaymentId": "pay_1", "razorpaySignature": s1},
        )
        assert p1_reg_res.status_code == 201
        assert p1_reg_res.json()["registration"]["status"] == "Approved"

        # P2 registers on Free tournament (starts Pending / unverified!)
        p2_body = {"teamName": "Beta", "captainIgn": "CapB", "inGameId": "222", "contact": "9123456789"}
        p2_reg = (await p2.post(f"/api/tournaments/{free_tid}/register", json=p2_body)).json()["registration"]
        assert p2_reg["status"] == "Pending"

        # 1. Admin enters Room ID & Password scheduled for 1 hour in the future
        future_ms = int(time.time() * 1000) + 3600_000
        save_paid = await adm.put(
            f"/api/admin/tournaments/{paid_tid}/room",
            json={"roomId": "88990011", "roomPassword": "UEC_SECRET_99", "releaseAt": future_ms},
        )
        assert save_paid.status_code == 200
        assert len(sent_whatsapp) == 0

        # 2. Raw DB does NOT store plaintext Room ID / Password, and /api/site-data does NOT leak them
        with sqlite3.connect(str(cfg.db_path)) as conn:
            row = conn.execute(
                "SELECT room_id_enc, room_password_enc FROM tournaments WHERE id = ?", (int(paid_tid),)
            ).fetchone()
            assert row[0] and row[0] != "88990011" and "88990011" not in row[0]
            assert row[1] and row[1] != "UEC_SECRET_99" and "UEC_SECRET_99" not in row[1]

        site_text = (await p1.get("/api/site-data")).text
        assert "88990011" not in site_text
        assert "UEC_SECRET_99" not in site_text

        # Before scheduled release time: Approved P1 sees roomReleasePending, NOT credentials
        my_p1_before = (await p1.get("/api/tournaments/my-registrations")).json()["registrations"][0]
        assert "roomCredentials" not in my_p1_before
        assert my_p1_before["roomReleasePending"]["releaseAt"] == future_ms

        # Admin overview sees decrypted credentials
        ov = (await adm.get("/api/admin/overview")).json()
        paid_admin = [x for x in ov["tournaments"] if x["id"] == paid_tid][0]
        assert paid_admin["roomId"] == "88990011"
        assert paid_admin["roomPassword"] == "UEC_SECRET_99"

        # 3. At release time: simulate time reached by setting releaseAt <= now and triggering scheduler
        past_ms = int(time.time() * 1000) - 1000
        res_rel = await adm.put(
            f"/api/admin/tournaments/{paid_tid}/room",
            json={"roomId": "88990011", "roomPassword": "UEC_SECRET_99", "releaseAt": past_ms},
        )
        assert res_rel.status_code == 200
        assert len(sent_whatsapp) == 1
        assert sent_whatsapp[0]["teamName"] == "Alpha"
        assert sent_whatsapp[0]["roomId"] == "88990011"
        assert sent_whatsapp[0]["roomPassword"] == "UEC_SECRET_99"

        # Running dispatch_due_rooms again does NOT duplicate messages
        await app.state.dispatch_due_rooms()
        assert len(sent_whatsapp) == 1

        # 4. Dashboard now displays credentials for P1
        my_p1_after = (await p1.get("/api/tournaments/my-registrations")).json()["registrations"][0]
        assert my_p1_after["roomCredentials"]["roomId"] == "88990011"
        assert my_p1_after["roomCredentials"]["roomPassword"] == "UEC_SECRET_99"

        # 5a. Player P3 registers & pays AFTER release -> receives WhatsApp & credentials immediately
        p3_body = {"teamName": "Gamma", "captainIgn": "CapG", "inGameId": "333", "contact": "9988776655"}
        o3 = (await p3.post(f"/api/tournaments/{paid_tid}/razorpay-order", json=p3_body)).json()["orderId"]
        s3 = hmac.new(cfg.razorpay_key_secret.encode("utf-8"), f"{o3}|pay_3".encode("utf-8"), hashlib.sha256).hexdigest()
        reg3_res = await p3.post(
            f"/api/tournaments/{paid_tid}/register",
            json={**p3_body, "razorpayOrderId": o3, "razorpayPaymentId": "pay_3", "razorpaySignature": s3},
        )
        assert reg3_res.status_code == 201
        reg3_data = reg3_res.json()["registration"]
        assert reg3_data["roomCredentials"]["roomId"] == "88990011"
        assert len(sent_whatsapp) == 2
        assert sent_whatsapp[1]["teamName"] == "Gamma"

        # 5b. Pending free/manual entry P2 gets room released ONLY after admin approves/verifies payment
        await adm.put(
            f"/api/admin/tournaments/{free_tid}/room",
            json={"roomId": "77665544", "roomPassword": "FFPASS", "releaseNow": True},
        )
        # Still Pending -> NOT notified and NO credentials on dashboard yet
        assert len(sent_whatsapp) == 2
        assert "roomCredentials" not in (await p2.get("/api/tournaments/my-registrations")).json()["registrations"][0]

        # Admin verifies & approves P2 -> WhatsApp fires + Dashboard reveals credentials immediately
        patch_p2 = await adm.patch(
            f"/api/admin/registrations/{p2_reg['id']}",
            json={"status": "Approved"},
        )
        assert patch_p2.status_code == 200
        assert patch_p2.json()["roomNotified"] is True
        assert len(sent_whatsapp) == 3
        assert sent_whatsapp[2]["teamName"] == "Beta"
        assert sent_whatsapp[2]["roomId"] == "77665544"
        assert (await p2.get("/api/tournaments/my-registrations")).json()["registrations"][0]["roomCredentials"]["roomId"] == "77665544"


@pytest.mark.asyncio
async def test_obs_stream_overlay_sync_and_sorting(tmp_path: Path, monkeypatch) -> None:
    def fake_verify(token: str, cfg: Settings) -> dict:
        if token == "adm":
            return {"uid": "uid_admin", "name": "Admin", "email": "admin@uec.gg", "role": "admin"}
        return {"uid": f"uid_{token}", "name": f"Player {token}", "email": f"{token}@uec.gg", "role": "member"}

    monkeypatch.setattr(main_module, "verify_firebase_id_token", fake_verify)
    cfg = _make_settings(tmp_path)
    app = main_module.create_app(cfg)
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as adm, \
        httpx.AsyncClient(transport=transport, base_url="http://testserver") as p1, \
        httpx.AsyncClient(transport=transport, base_url="http://testserver") as p2:
        for client, tok in ((adm, "adm"), (p1, "p1"), (p2, "p2")):
            assert (await client.post("/api/auth/firebase", json={"id_token": tok})).status_code == 200

        t_res = await adm.post(
            "/api/admin/tournaments",
            json={"title": "Esports Cup", "game": "BGMI", "status": "Open", "schedule": "Match 1"},
        )
        tid = t_res.json()["tournament"]["id"]

        r1 = await p1.post(f"/api/tournaments/{tid}/register", json={"teamName": "Blitz Squadron", "captainIgn": "B1", "inGameId": "1", "contact": "9876543210"})
        r2 = await p2.post(f"/api/tournaments/{tid}/register", json={"teamName": "Pressure Crew", "captainIgn": "P1", "inGameId": "2", "contact": "9876543211"})
        assert r1.status_code == 201
        assert r2.status_code == 201
        await adm.patch(f"/api/admin/registrations/{r1.json()['registration']['id']}", json={"status": "Approved"})

        # Public overlay read before admin save starts OFF and auto-seeds Approved squads
        ov_init = (await p1.get(f"/api/overlay/{tid}")).json()["overlay"]
        assert ov_init["visible"] is False
        assert ov_init["title"] == "ESPORTS CUP"
        assert [r["teamName"] for r in ov_init["rows"]] == ["Blitz Squadron"]

        # Non-admin update rejected
        assert (await p1.put(f"/api/admin/overlay/{tid}", json={"title": "Hack"})).status_code == 403

        # Admin saves points & sorts descending by totalPts
        upd = await adm.put(
            f"/api/admin/overlay/{tid}",
            json={
                "title": "ESPORTS CUP",
                "subtitle": "STANDINGS",
                "matchLabel": "MATCH 2 · MIRAMAR",
                "scene": "standings",
                "theme": "cup-violet",
                "rows": [
                    {"teamName": "Blitz Squadron", "kills": 10, "placePts": 10},
                    {"teamName": "Custom Invited", "kills": 20, "placePts": 15},
                ],
            },
        )
        assert upd.status_code == 200
        saved = upd.json()["overlay"]
        assert saved["theme"] == "cup-violet"
        assert saved["rows"][0]["teamName"] == "Custom Invited"
        assert saved["rows"][0]["totalPts"] == 35
        assert saved["rows"][1]["totalPts"] == 20

        # Approving P2 then syncing merges Pressure Crew without resetting existing scores
        await adm.patch(f"/api/admin/registrations/{r2.json()['registration']['id']}", json={"status": "Approved"})
        synced = (await adm.post(f"/api/admin/overlay/{tid}/sync-squads")).json()["overlay"]
        names = [r["teamName"] for r in synced["rows"]]
        assert names == ["Custom Invited", "Blitz Squadron", "Pressure Crew"]
        assert synced["rows"][0]["totalPts"] == 35
        assert synced["rows"][2]["totalPts"] == 0

        # Starting Soon scene with countdown + Paused scene
        start_res = await adm.put(
            f"/api/admin/overlay/{tid}",
            json={"scene": "starting", "countdownSeconds": 300, "rows": synced["rows"]},
        )
        assert start_res.status_code == 200
        start_ov = start_res.json()["overlay"]
        assert start_ov["scene"] == "starting"
        assert start_ov["countdownEndsAt"] > start_ov["updatedAt"]

        pause_res = await adm.put(
            f"/api/admin/overlay/{tid}",
            json={
                "scene": "paused",
                "visible": False,
                "sceneToggles": {"hud": False, "standings": True},
                "customLinks": [
                    {"id": "caster-1", "label": "Caster HUD", "scene": "hud", "enabled": True},
                    {"id": "caster-2", "label": "Backup", "scene": "invalid-scene", "enabled": False},
                ],
                "rows": synced["rows"],
            },
        )
        assert pause_res.status_code == 200
        pause_ov = pause_res.json()["overlay"]
        assert pause_ov["scene"] == "paused"
        assert pause_ov["visible"] is False
        assert pause_ov["sceneToggles"]["hud"] is False
        assert pause_ov["sceneToggles"]["standings"] is True
        assert pause_ov["customLinks"][0]["id"] == "caster-1"
        assert pause_ov["customLinks"][1]["scene"] == "auto"
        assert pause_ov["customLinks"][1]["enabled"] is False

        # Re-syncing squads keeps Master ON/OFF, sceneToggles, and customLinks intact
        resynced = (await adm.post(f"/api/admin/overlay/{tid}/sync-squads")).json()["overlay"]
        assert resynced["visible"] is False
        assert resynced["sceneToggles"]["hud"] is False
        assert len(resynced["customLinks"]) == 2

        # Lower-third alert + newsletter subscription + social/broadcast settings
        lt_res = await adm.put(
            f"/api/admin/overlay/{tid}",
            json={
                "scene": "hud",
                "visible": True,
                "lowerThirdTitle": "MVP",
                "lowerThirdText": "TEAM FIRE · 9 KILLS",
                "lowerThirdDurationSec": 10,
                "rows": synced["rows"],
            },
        )
        assert lt_res.status_code == 200
        lt_ov = lt_res.json()["overlay"]
        assert lt_ov["lowerThirdTitle"] == "MVP"
        assert lt_ov["lowerThirdExpiresAt"] > lt_ov["updatedAt"]

        sub_res = await p1.post("/api/newsletter", json={"email": "player@uec.gg", "source": "/social-media.html"})
        assert sub_res.status_code == 201
        subs = (await adm.get("/api/admin/newsletter")).json()["subscribers"]
        assert len(subs) == 1
        assert subs[0]["email"] == "player@uec.gg"
        assert (await adm.delete(f"/api/admin/newsletter/{subs[0]['id']}")).status_code == 200

        bc_res = await adm.put(
            "/api/admin/settings",
            json={
                "broadcastLiveEnabled": True,
                "broadcastOverlayKey": str(tid),
                "broadcastStreams": [{"id": "s1", "label": "Main", "url": "https://youtu.be/dQw4w9WgXcQ", "enabled": True}],
                "socialLinks": [{"id": "w1", "platform": "whatsapp", "label": "WA", "description": "Alerts", "url": "https://chat.whatsapp.com/test", "enabled": True}],
                "upiScannerEnabled": True,
                "upiId": "uec@okaxis",
                "upiPayeeName": "UEC Cup",
            },
        )
        assert bc_res.status_code == 200
        assert bc_res.json()["settings"]["broadcastLiveEnabled"] is True
        assert bc_res.json()["settings"]["upiScannerEnabled"] is True
        assert bc_res.json()["settings"]["upiId"] == "uec@okaxis"


def test_sheets_helpers_and_xlsx_export() -> None:
    import io
    import zipfile
    from backend.sheets_service import (
        APPROVED_SHEET_HEADERS,
        build_approved_rows_for_tournament,
        build_approved_xlsx_bytes,
        build_tournament_tab_titles,
        extract_google_sheet_id,
        normalize_google_sheet_url,
    )

    sheet_id = "1AbCDefGhIjKlMnOpQrStUvWxYz0123456789abcd"
    assert extract_google_sheet_id(f"https://docs.google.com/spreadsheets/d/{sheet_id}/edit#gid=0") == sheet_id
    assert extract_google_sheet_id(sheet_id) == sheet_id
    assert extract_google_sheet_id("not-a-valid-sheet") == ""
    assert normalize_google_sheet_url(sheet_id) == f"https://docs.google.com/spreadsheets/d/{sheet_id}/edit"

    tabs = build_tournament_tab_titles([
        {"id": "1", "title": "BGMI: Cup [S1]"},
        {"id": "2", "title": "BGMI: Cup [S1]"},
    ])
    assert tabs["1"] != tabs["2"]
    assert ":" not in tabs["1"] and "[" not in tabs["1"]

    tournaments = [{"id": "1", "title": "BGMI Cup", "game": "BGMI", "schedule": "Sun 8 PM", "prize": "₹1000", "entryFee": "₹50"}]
    regs = [
        {
            "id": "10",
            "tournamentId": "1",
            "tournamentTitle": "BGMI Cup",
            "game": "BGMI",
            "uid": "u1",
            "userName": "Alice",
            "userEmail": "alice@uec.gg",
            "teamName": "Team Alpha",
            "captainIgn": "AlphaCap",
            "inGameId": "5123456",
            "squadPlayers": "P1, P2, P3, P4",
            "contact": "+919876543210",
            "paymentRef": "pay_123",
            "paymentStatus": "Paid",
            "razorpayOrderId": "order_1",
            "razorpayPaymentId": "pay_123",
            "amountPaise": 5000,
            "status": "Approved",
            "roomNotifiedAt": 0,
            "createdAt": 1700000000000,
        },
        {
            "id": "11",
            "tournamentId": "1",
            "status": "Pending",
            "teamName": "Team Pending",
            "captainIgn": "PendCap",
            "createdAt": 1700000005000,
        },
    ]
    rows = build_approved_rows_for_tournament(tournaments[0], regs)
    assert len(rows) == 1
    assert APPROVED_SHEET_HEADERS[:5] == ["S.No", "Name", "Phone", "Email", "Team Name"]
    assert rows[0][0] == 1
    assert rows[0][1] == "Alice"
    assert rows[0][2] == "+919876543210"
    assert rows[0][3] == "alice@uec.gg"
    assert rows[0][4] == "Team Alpha"
    assert rows[0][13] == 50.0

    xlsx_bytes = build_approved_xlsx_bytes(tournaments, regs)
    with zipfile.ZipFile(io.BytesIO(xlsx_bytes), "r") as zf:
        names = set(zf.namelist())
        assert "[Content_Types].xml" in names
        assert "xl/workbook.xml" in names
        assert "xl/worksheets/sheet1.xml" in names
        sheet_xml = zf.read("xl/worksheets/sheet1.xml").decode("utf-8")
        assert "Team Alpha" in sheet_xml
        assert "Team Pending" not in sheet_xml


@pytest.mark.asyncio
async def test_linked_sheet_autosync_and_excel_export_endpoints(tmp_path: Path, monkeypatch) -> None:
    import io
    import zipfile
    from backend import sheets_service

    monkeypatch.setattr(
        main_module,
        "verify_firebase_id_token",
        lambda token, cfg: {
            "uid": "admin_1" if token == "admin-tok" else "player_1",
            "name": "Admin" if token == "admin-tok" else "Captain One",
            "email": "admin@uec.gg" if token == "admin-tok" else "cap1@uec.gg",
            "photoURL": "",
        },
    )

    synced_calls = []

    async def fake_post_webhook(webhook_url, tournament, tab_title, sheet_id, rows):
        synced_calls.append({
            "webhookUrl": webhook_url,
            "tournamentId": str(tournament["id"]),
            "tabTitle": tab_title,
            "sheetId": sheet_id,
            "rows": rows,
        })

    monkeypatch.setattr(sheets_service, "_post_webhook_sync", fake_post_webhook)

    app = main_module.create_app(_make_settings(tmp_path))
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as adm, \
               httpx.AsyncClient(transport=transport, base_url="http://testserver") as plr:
        assert (await adm.post("/api/auth/firebase", json={"id_token": "admin-tok"})).status_code == 200
        assert (await plr.post("/api/auth/firebase", json={"id_token": "player-tok"})).status_code == 200

        t_res = await adm.post(
            "/api/admin/tournaments",
            json={"title": "UEC Winter Cup", "game": "BGMI", "status": "Open", "entryFee": "Free", "maxSlots": 16},
        )
        assert t_res.status_code == 201
        tid = t_res.json()["tournament"]["id"]

        # Configure webhook-mode Google Sheet sync (without hitting external Google API)
        cfg_res = await adm.put(
            "/api/admin/settings",
            json={
                "googleSheetUrl": "",
                "googleSheetWebhookUrl": "https://script.google.com/macros/s/test-sheet/exec",
                "googleSheetAutoSync": True,
            },
        )
        assert cfg_res.status_code == 200

        # Ensure private googleSheet* settings are stripped from public /api/site-data
        pub_data = (await plr.get("/api/site-data")).json()
        assert not any(k.startswith("googleSheet") for k in pub_data["settings"].keys())

        reg_res = await plr.post(
            f"/api/tournaments/{tid}/register",
            json={
                "teamName": "Valkyrie Squad",
                "captainIgn": "ValkCap",
                "inGameId": "599887766",
                "squadPlayers": "ValkCap, Valk2, Valk3, Valk4",
                "contact": "9876543210",
            },
        )
        assert reg_res.status_code == 201
        reg_id = reg_res.json()["registration"]["id"]
        # Pending registration must not trigger Approved sheet sync yet
        assert len(synced_calls) == 0

        # Approving registration triggers auto-sync with the Approved player
        patch_res = await adm.patch(f"/api/admin/registrations/{reg_id}", json={"status": "Approved"})
        assert patch_res.status_code == 200
        assert patch_res.json()["sheetSynced"] is True
        assert len(synced_calls) == 1
        assert synced_calls[-1]["tabTitle"] == "UEC Winter Cup"
        assert len(synced_calls[-1]["rows"]) == 1
        assert synced_calls[-1]["rows"][0][1] == "Captain One"
        assert synced_calls[-1]["rows"][0][2] == "9876543210"
        assert synced_calls[-1]["rows"][0][3] == "cap1@uec.gg"
        assert synced_calls[-1]["rows"][0][4] == "Valkyrie Squad"

        # Download Excel (.xlsx) endpoint returns valid multi-tab workbook with Approved squad
        xlsx_res = await adm.get(f"/api/admin/registrations/export.xlsx?tournamentId={tid}")
        assert xlsx_res.status_code == 200
        assert "spreadsheetml.sheet" in xlsx_res.headers["content-type"]
        with zipfile.ZipFile(io.BytesIO(xlsx_res.content), "r") as zf:
            xml = zf.read("xl/worksheets/sheet1.xml").decode("utf-8")
            assert "Valkyrie Squad" in xml
            assert "9876543210" in xml

        # Rejecting/unapproving registration re-syncs with 0 approved rows
        rej_res = await adm.patch(f"/api/admin/registrations/{reg_id}", json={"status": "Rejected"})
        assert rej_res.status_code == 200
        assert rej_res.json()["sheetSynced"] is True
        assert len(synced_calls) == 2
        assert len(synced_calls[-1]["rows"]) == 0

        # Manual sync endpoint works
        manual_res = await adm.post("/api/admin/sheets/sync", json={"tournamentId": tid})
        assert manual_res.status_code == 200
        assert manual_res.json()["ok"] is True
        assert manual_res.json()["syncedCount"] == 1


@pytest.mark.asyncio
async def test_approval_mail_script_and_admin_hook(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from backend.mail_service import build_approval_email
    from backend.send_approval_mails import process_approved_mails

    cfg = _make_settings(tmp_path)
    cfg.smtp_host = "smtp.example.com"
    cfg.smtp_port = 587
    cfg.smtp_user = "bot@uec.gg"
    cfg.smtp_password = "app-password"
    cfg.smtp_from = "UEC <bot@uec.gg>"

    store = SQLiteStore(cfg.db_path)
    store.init()
    t = store.create_tournament(
        title="UEC Mail Cup",
        game="BGMI",
        schedule="Fri 8 PM",
        entry_fee="Free",
        prize="₹1,000",
        status_label="Open",
    )
    reg_approved = store.create_registration(
        tournament_id=t["id"],
        tournament_title=t["title"],
        game="BGMI",
        uid="u-mail-1",
        user_name="Alpha Cap",
        user_email="alpha@uec.gg",
        team_name="Alpha <Squad>",
        captain_ign="AlphaIGN",
        in_game_id="512345678",
        squad_players="AlphaIGN, P2, P3, P4",
        contact="9876543210",
        status_label="Approved",
    )
    store.create_registration(
        tournament_id=t["id"],
        tournament_title=t["title"],
        game="BGMI",
        uid="u-mail-2",
        user_name="Pending Cap",
        user_email="pending@uec.gg",
        team_name="Pending Squad",
        captain_ign="PendIGN",
        in_game_id="599999999",
        squad_players="",
        contact="9876543211",
        status_label="Pending",
    )
    store.create_registration(
        tournament_id=t["id"],
        tournament_title=t["title"],
        game="BGMI",
        uid="u-mail-3",
        user_name="No Email Cap",
        user_email="",
        team_name="NoEmail Squad",
        captain_ign="NoMailIGN",
        in_game_id="588888888",
        squad_players="",
        contact="9876543212",
        status_label="Approved",
    )

    msg = build_approval_email(reg_approved, tournament=t, from_addr=cfg.smtp_from)
    assert msg["To"] == "alpha@uec.gg"
    assert "Alpha <Squad>" in msg["Subject"]
    assert msg.get_content_type() == "text/plain"
    assert msg.get_body(preferencelist=("html",)) is None
    text_part = msg.get_content()
    assert "SQUAD SLOT APPROVED" in text_part
    assert "Alpha <Squad>" in text_part
    assert reg_approved["inGameId"] in text_part
    assert reg_approved["captainIgn"] in text_part

    state_file = tmp_path / "sent_log.json"
    dry_summary = process_approved_mails(store, cfg, dry_run=True, state_file=state_file)
    assert dry_summary["approved_total"] == 2
    assert dry_summary["would_send"] == 1
    assert dry_summary["skipped_no_email"] == 1
    assert not state_file.exists()

    sent_calls = []

    def fake_sender(reg, tournament, s_cfg):
        sent_calls.append(reg["userEmail"])
        return {"ok": True, "to": reg["userEmail"]}

    send_summary = process_approved_mails(store, cfg, state_file=state_file, sender_fn=fake_sender)
    assert send_summary["sent"] == 1
    assert send_summary["skipped_no_email"] == 1
    assert sent_calls == ["alpha@uec.gg"]

    # Second run skips already-sent registration
    second_summary = process_approved_mails(store, cfg, state_file=state_file, sender_fn=fake_sender)
    assert second_summary["sent"] == 0
    assert second_summary["skipped_already_sent"] == 1

    # Admin approval endpoint triggers mailSent when SMTP is enabled
    sent_log_default = tmp_path / "api_sent_log.json"
    monkeypatch.setattr(main_module, "DEFAULT_SENT_LOG_PATH", sent_log_default)

    hook_calls = []

    async def fake_async_send(reg, tournament, s_cfg):
        hook_calls.append(reg["userEmail"])
        return {"ok": True, "to": reg["userEmail"]}

    monkeypatch.setattr(main_module, "send_approval_email", fake_async_send)
    monkeypatch.setattr(
        main_module,
        "verify_firebase_id_token",
        lambda token, s_cfg: {
            "uid": "admin-mail" if token == "admin-tok" else "player-hook",
            "name": "Admin" if token == "admin-tok" else "HookCap",
            "email": "admin@uec.gg" if token == "admin-tok" else "hookcap@uec.gg",
            "photoURL": "",
        },
    )

    app = main_module.create_app(cfg)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as adm, \
               httpx.AsyncClient(transport=transport, base_url="http://testserver") as p1:
        assert (await adm.post("/api/auth/firebase", json={"id_token": "admin-tok"})).status_code == 200
        assert (await p1.post("/api/auth/firebase", json={"id_token": "player-tok"})).status_code == 200

        t_res = await adm.post(
            "/api/admin/tournaments",
            json={"title": "Hook Cup", "game": "BGMI", "schedule": "Sat 8 PM", "entryFee": "Free", "status": "Open"},
        )
        tid = t_res.json()["tournament"]["id"]
        r_res = await p1.post(
            f"/api/tournaments/{tid}/register",
            json={
                "teamName": "Hook Squad",
                "captainIgn": "HookCap",
                "inGameId": "544444444",
                "squadPlayers": "HookCap",
                "contact": "9876500000",
            },
        )
        assert r_res.status_code == 201
        rid = r_res.json()["registration"]["id"]

        patch_res = await adm.patch(f"/api/admin/registrations/{rid}", json={"status": "Approved"})
        assert patch_res.status_code == 200
        assert patch_res.json()["mailSent"] is True
        assert hook_calls == ["hookcap@uec.gg"]

        # Bulk send-mails skips already-emailed squad unless resend=True
        bulk_skip = await adm.post("/api/admin/registrations/send-mails", json={"tournamentId": tid, "resend": False})
        assert bulk_skip.status_code == 200
        assert bulk_skip.json()["sent"] == 0
        assert bulk_skip.json()["skippedAlreadySent"] == 1

        bulk_resend = await adm.post("/api/admin/registrations/send-mails", json={"tournamentId": tid, "resend": True})
        assert bulk_resend.status_code == 200
        assert bulk_resend.json()["sent"] == 1

        # Single-registration send-mail endpoint works
        single_res = await adm.post(f"/api/admin/registrations/{rid}/send-mail")
        assert single_res.status_code == 200
        assert single_res.json()["to"] == "hookcap@uec.gg"
        assert len(hook_calls) == 3


def test_mail_webhook_delivery_prefers_apps_script(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from backend.mail_service import send_approval_email_sync

    cfg = _make_settings(tmp_path)
    cfg.mail_webhook_url = "https://script.google.com/macros/s/test-mail/exec"
    cfg.mail_webhook_secret = "uec-mail-sec"
    cfg.smtp_user = "ignored@uec.gg"
    cfg.smtp_password = "bad"
    assert cfg.mail_webhook_enabled is True
    assert cfg.mail_enabled is True

    posted = []

    class DummyResp:
        status_code = 200

        def json(self):
            return {"ok": True}

    class DummyClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, json=None):
            posted.append({"url": url, "json": json})
            return DummyResp()

    monkeypatch.setattr("backend.mail_service.httpx.Client", DummyClient)

    res = send_approval_email_sync(
        {
            "id": "r1",
            "userEmail": "team@uec.gg",
            "teamName": "Webhook Squad",
            "captainIgn": "WebCap",
            "inGameId": "500111222",
            "tournamentTitle": "Webhook Cup",
            "game": "BGMI",
        },
        {"id": "1", "title": "Webhook Cup", "game": "BGMI", "schedule": "Sun 7 PM"},
        cfg,
    )
    assert res["ok"] is True
    assert res["provider"] == "webhook"
    assert len(posted) == 1
    assert posted[0]["url"] == cfg.mail_webhook_url
    assert posted[0]["json"]["to"] == "team@uec.gg"
    assert posted[0]["json"]["secret"] == "uec-mail-sec"
    assert "htmlBody" not in posted[0]["json"]
    assert "Webhook Squad" in posted[0]["json"]["textBody"]


@pytest.mark.asyncio
async def test_room_credentials_push_to_mail(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from backend.send_approval_mails import process_room_mails

    cfg = _make_settings(tmp_path)
    cfg.mail_webhook_url = "https://script.google.com/macros/s/test-room-mail/exec"
    monkeypatch.setattr(main_module, "DEFAULT_SENT_LOG_PATH", tmp_path / "approval_sent.json")
    monkeypatch.setattr(main_module, "DEFAULT_ROOM_SENT_LOG_PATH", tmp_path / "room_sent.json")

    room_mail_calls = []

    async def fake_room_mail(reg, tournament, room_id, room_password, s_cfg):
        room_mail_calls.append(
            {
                "email": reg.get("userEmail"),
                "team": reg.get("teamName"),
                "roomId": room_id,
                "roomPassword": room_password,
            }
        )
        return {"ok": True, "to": reg.get("userEmail")}

    async def fake_approval_mail(reg, tournament, s_cfg):
        return {"ok": True, "to": reg.get("userEmail")}

    monkeypatch.setattr(main_module, "send_room_credentials_email", fake_room_mail)
    monkeypatch.setattr(main_module, "send_approval_email", fake_approval_mail)
    monkeypatch.setattr(
        main_module,
        "verify_firebase_id_token",
        lambda token, s_cfg: {
            "uid": "adm-rm" if token == "adm" else ("u1-rm" if token == "p1" else "u2-rm"),
            "name": "Admin" if token == "adm" else ("Cap1" if token == "p1" else "Cap2"),
            "email": "admin@uec.gg" if token == "adm" else ("cap1@uec.gg" if token == "p1" else "cap2@uec.gg"),
            "photoURL": "",
        },
    )

    app = main_module.create_app(cfg)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as adm, \
               httpx.AsyncClient(transport=transport, base_url="http://testserver") as p1, \
               httpx.AsyncClient(transport=transport, base_url="http://testserver") as p2:
        assert (await adm.post("/api/auth/firebase", json={"id_token": "adm"})).status_code == 200
        assert (await p1.post("/api/auth/firebase", json={"id_token": "p1"})).status_code == 200
        assert (await p2.post("/api/auth/firebase", json={"id_token": "p2"})).status_code == 200

        t_res = await adm.post(
            "/api/admin/tournaments",
            json={"title": "Room Mail Cup", "game": "BGMI", "entryFee": "Free", "status": "Open"},
        )
        tid = t_res.json()["tournament"]["id"]

        r1 = (await p1.post(
            f"/api/tournaments/{tid}/register",
            json={"teamName": "Alpha", "captainIgn": "Cap1", "inGameId": "111", "contact": "9876543210"},
        )).json()["registration"]["id"]
        r2 = (await p2.post(
            f"/api/tournaments/{tid}/register",
            json={"teamName": "Beta", "captainIgn": "Cap2", "inGameId": "222", "contact": "9876543211"},
        )).json()["registration"]["id"]

        # Approve only P1 first
        assert (await adm.patch(f"/api/admin/registrations/{r1}", json={"status": "Approved"})).status_code == 200

        # Release Room ID & Password -> emails P1 automatically, not Pending P2
        rel = await adm.put(
            f"/api/admin/tournaments/{tid}/room",
            json={"roomId": "990011", "roomPassword": "PASS1", "releaseNow": True},
        )
        assert rel.status_code == 200
        assert rel.json()["dispatch"]["mailSent"] == 1
        assert len(room_mail_calls) == 1
        assert room_mail_calls[0] == {"email": "cap1@uec.gg", "team": "Alpha", "roomId": "990011", "roomPassword": "PASS1"}

        # Approving P2 after release -> immediately pushes Room ID & Password email to P2
        assert (await adm.patch(f"/api/admin/registrations/{r2}", json={"status": "Approved"})).status_code == 200
        assert len(room_mail_calls) == 2
        assert room_mail_calls[1] == {"email": "cap2@uec.gg", "team": "Beta", "roomId": "990011", "roomPassword": "PASS1"}

        # Manual Send Room Mails button skips already-sent unless resend=True
        btn_skip = await adm.post(f"/api/admin/tournaments/{tid}/room/send-mails", json={"resend": False})
        assert btn_skip.status_code == 200
        assert btn_skip.json()["sent"] == 0
        assert btn_skip.json()["skippedAlreadySent"] == 2

        btn_resend = await adm.post(f"/api/admin/tournaments/{tid}/room/send-mails", json={"resend": True})
        assert btn_resend.status_code == 200
        assert btn_resend.json()["sent"] == 2

        # Updating Room Password automatically emails new credentials to both squads
        rel2 = await adm.put(
            f"/api/admin/tournaments/{tid}/room",
            json={"roomId": "990011", "roomPassword": "PASS2", "releaseNow": True},
        )
        assert rel2.status_code == 200
        assert rel2.json()["dispatch"]["mailSent"] == 2

        # CLI process_room_mails also works cleanly
        cli_calls = []
        cli_summary = process_room_mails(
            main_module.create_store(cfg),
            cfg,
            tournament_id=tid,
            state_file=tmp_path / "cli_room_sent.json",
            sender_fn=lambda reg, t, rid, rpw, s_cfg: (cli_calls.append((reg["userEmail"], rid, rpw)) or {"ok": True}),
        )
        assert cli_summary["sent"] == 2
        assert len(cli_calls) == 2


@pytest.mark.asyncio
async def test_newsletter_auto_alerts_and_custom_broadcast(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = _make_settings(tmp_path)
    cfg.mail_webhook_url = "https://script.google.com/macros/s/fake/exec"

    sent_alerts = []

    async def fake_send_nl(to_email: str, subject: str, text_body: str, s_cfg: Settings) -> dict:
        sent_alerts.append({"to": to_email, "subject": subject, "body": text_body})
        return {"ok": True, "provider": "webhook", "to": to_email}

    def fake_verify(id_token: str, s_cfg: Settings) -> dict:
        return {"uid": "uid_admin", "name": "Admin", "email": "admin@uec.gg", "role": "admin"}

    monkeypatch.setattr(main_module, "send_newsletter_alert_email", fake_send_nl)
    monkeypatch.setattr(main_module, "verify_firebase_id_token", fake_verify)

    app = main_module.create_app(cfg)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        assert (await client.post("/api/newsletter", json={"email": "sub1@uec.gg", "source": "index.html"})).status_code == 201
        assert (await client.post("/api/newsletter", json={"email": "sub2@uec.gg", "source": "blog.html"})).status_code == 201

        assert (await client.post("/api/auth/firebase", json={"id_token": "adm"})).status_code == 200

        # Auto-alert on creating Open tournament
        t_res = await client.post(
            "/api/admin/tournaments",
            json={"title": "Winter Scrims #1", "game": "BGMI", "schedule": "Sun 8 PM", "status": "Open"},
        )
        assert t_res.status_code == 201
        assert t_res.json()["newsletterAlert"]["sent"] == 2
        assert len(sent_alerts) == 2
        assert "[UEC] New Tournament: Winter Scrims #1" in sent_alerts[0]["subject"]

        # Auto-alert on publishing blog post
        b_res = await client.post(
            "/api/admin/blog",
            json={"title": "Rules Updated", "category": "Community", "summary": "New fair play rules."},
        )
        assert b_res.status_code == 201
        assert b_res.json()["newsletterAlert"]["sent"] == 2
        assert len(sent_alerts) == 4
        assert "[UEC] Community: Rules Updated" in sent_alerts[2]["subject"]

        # Pausing newsletterAutoAlert stops automatic sends
        assert (await client.put("/api/admin/settings", json={"newsletterAutoAlert": False})).status_code == 200
        b_paused = await client.post(
            "/api/admin/blog",
            json={"title": "Quiet Post", "category": "Community", "summary": "Silent update."},
        )
        assert b_paused.status_code == 201
        assert b_paused.json()["newsletterAlert"] is None
        assert len(sent_alerts) == 4

        # Manual custom alert broadcast rejects unsafe link and delivers safe broadcast
        bad_nl = await client.post(
            "/api/admin/newsletter/send-alert",
            json={"subject": "Special Cup", "message": "Join now!", "linkUrl": "javascript:alert(1)"},
        )
        assert bad_nl.status_code == 422

        ok_nl = await client.post(
            "/api/admin/newsletter/send-alert",
            json={"subject": "Special Cup", "message": "Finals tonight at 9 PM!", "linkUrl": "https://uec.pages.dev/tournaments.html"},
        )
        assert ok_nl.status_code == 200
        assert ok_nl.json()["sent"] == 2
        assert len(sent_alerts) == 6
        assert "[UEC] Special Cup" in sent_alerts[4]["subject"]
        assert "Finals tonight at 9 PM!" in sent_alerts[4]["body"]



