import json
import sqlite3
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

SLOT_HOLD_TTL_MS = 5 * 60 * 1000


class TournamentNotFoundError(Exception):
    pass


class TournamentClosedError(Exception):
    pass


class DuplicateRegistrationError(Exception):
    pass


class SlotFullError(Exception):
    pass

DEFAULT_SITE_SETTINGS: Dict[str, Any] = {
    "heroTagline": "INDEPENDENT ESPORTS COMMUNITY",
    "heroTitle": "PLAY. COMPETE. UNITE.",
    "heroSubtitle": "YOUR GAME. YOUR TEAM. YOUR COMMUNITY.",
    "heroDescription": "A growing esports community bringing college gamers together through competitive gaming, teamwork and tournaments.",
    "aboutTitle": "MORE THAN JUST GAMING.",
    "aboutDescription": "Unite Esports Community is an independent esports organization built to connect college students who share a passion for competitive gaming. We provide a platform for players to connect, build teams, participate in tournaments and grow together.",
    "tournamentsTitle": "THE COMPETITION STARTS HERE.",
    "tournamentsSubtitle": "Get ready for exciting community tournaments, competitive matches and opportunities to showcase your gaming skills.",
    "tournamentsStatus": "UPCOMING EVENTS – COMING SOON.",
    "contactEmail": "uniteesportscommunity@gmail.com",
    "legalEntityName": "UNITE ESPORTS COMMUNITY (UEC)",
    "supportPhone": "",
    "businessAddress": "",
    "discordUrl": "#",
    "instagramUrl": "https://www.instagram.com/uniteesportscommunity/",
    "youtubeUrl": "https://www.youtube.com/@uniteesportscommunity",
    "chatEnabled": True,
    "announcement": "",
    "announcementPopupEnabled": False,
    "announcementPopupTitle": "",
    "announcementPopupMessage": "",
    "announcementPopupImageUrl": "",
    "announcementPopupButtonText": "",
    "announcementPopupButtonUrl": "",
    "discordServerId": "",
    "socialLinks": [],
    "videoHighlights": [],
    "broadcastLiveEnabled": False,
    "broadcastOverlayKey": "default",
    "broadcastStreams": [],
    "broadcastSchedule": [],
    "broadcastArchives": [],
    "upiScannerEnabled": False,
    "upiId": "",
    "upiPayeeName": "Unite Esports Community",
    "newsletterAutoAlert": True,
    "googleSheetUrl": "",
    "googleSheetAutoSync": True,
    "googleSheetWebhookUrl": "",
    "googleSheetTournamentUrls": {},
    "googleSheetSyncState": {},
}

DEFAULT_TEAM_MEMBERS: List[Dict[str, str]] = [
    {
        "name": "Community Lead",
        "role": "Founder & Management",
        "division": "Leadership",
        "bio": "Community vision, partnerships, and college outreach.",
        "icon": "fas fa-crown",
    },
    {
        "name": "BGMI Lead",
        "role": "BGMI Division",
        "division": "BGMI",
        "bio": "Custom rooms, scrim schedules, and squad coordination.",
        "icon": "fas fa-crosshairs",
    },
    {
        "name": "Free Fire MAX Lead",
        "role": "Free Fire Division",
        "division": "Free Fire MAX",
        "bio": "Clash Squad, Battle Royale rooms, and roster support.",
        "icon": "fas fa-fire",
    },
    {
        "name": "Tournament Ops",
        "role": "Events & Moderators",
        "division": "Operations",
        "bio": "Brackets, fair play checks, and community chat.",
        "icon": "fas fa-trophy",
    },
]


class SQLiteStore:
    backend_name = "sqlite"

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        return conn

    def init(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS members (
                    uid TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    email TEXT NOT NULL DEFAULT '',
                    photo_url TEXT NOT NULL DEFAULT '',
                    is_banned INTEGER NOT NULL DEFAULT 0,
                    created_at INTEGER NOT NULL,
                    last_seen_at INTEGER NOT NULL
                )
                """
            )
            cols = {row["name"] for row in conn.execute("PRAGMA table_info(members)").fetchall()}
            if "is_banned" not in cols:
                conn.execute("ALTER TABLE members ADD COLUMN is_banned INTEGER NOT NULL DEFAULT 0")

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS chat_messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    uid TEXT NOT NULL,
                    name TEXT NOT NULL,
                    text TEXT NOT NULL,
                    created_at INTEGER NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_chat_messages_created_at
                ON chat_messages (created_at, id)
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS site_settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS tournaments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    game TEXT NOT NULL,
                    schedule TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'Upcoming',
                    prize TEXT NOT NULL DEFAULT '',
                    register_url TEXT NOT NULL DEFAULT '',
                    entry_fee TEXT NOT NULL DEFAULT '',
                    qr_code_url TEXT NOT NULL DEFAULT '',
                    max_slots INTEGER NOT NULL DEFAULT 0,
                    room_id_enc TEXT NOT NULL DEFAULT '',
                    room_password_enc TEXT NOT NULL DEFAULT '',
                    room_release_at INTEGER NOT NULL DEFAULT 0,
                    room_updated_at INTEGER NOT NULL DEFAULT 0,
                    room_released_at INTEGER NOT NULL DEFAULT 0,
                    created_at INTEGER NOT NULL
                )
                """
            )
            t_cols = {row[1] for row in conn.execute("PRAGMA table_info(tournaments)").fetchall()}
            for col_name, col_def in (
                ("max_slots", "INTEGER NOT NULL DEFAULT 0"),
                ("entry_fee", "TEXT NOT NULL DEFAULT ''"),
                ("qr_code_url", "TEXT NOT NULL DEFAULT ''"),
                ("room_id_enc", "TEXT NOT NULL DEFAULT ''"),
                ("room_password_enc", "TEXT NOT NULL DEFAULT ''"),
                ("room_release_at", "INTEGER NOT NULL DEFAULT 0"),
                ("room_updated_at", "INTEGER NOT NULL DEFAULT 0"),
                ("room_released_at", "INTEGER NOT NULL DEFAULT 0"),
            ):
                if col_name not in t_cols:
                    conn.execute(f"ALTER TABLE tournaments ADD COLUMN {col_name} {col_def}")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS tournament_registrations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    tournament_id INTEGER NOT NULL,
                    tournament_title TEXT NOT NULL,
                    game TEXT NOT NULL,
                    uid TEXT NOT NULL,
                    user_name TEXT NOT NULL,
                    user_email TEXT NOT NULL DEFAULT '',
                    team_name TEXT NOT NULL,
                    captain_ign TEXT NOT NULL,
                    in_game_id TEXT NOT NULL,
                    squad_players TEXT NOT NULL DEFAULT '',
                    contact TEXT NOT NULL DEFAULT '',
                    payment_ref TEXT NOT NULL DEFAULT '',
                    payment_status TEXT NOT NULL DEFAULT 'Pending',
                    razorpay_order_id TEXT NOT NULL DEFAULT '',
                    razorpay_payment_id TEXT NOT NULL DEFAULT '',
                    amount_paise INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'Pending',
                    room_notified_at INTEGER NOT NULL DEFAULT 0,
                    room_notify_error TEXT NOT NULL DEFAULT '',
                    created_at INTEGER NOT NULL,
                    UNIQUE(tournament_id, uid)
                )
                """
            )
            r_cols = {row[1] for row in conn.execute("PRAGMA table_info(tournament_registrations)").fetchall()}
            for col_name, col_def in (
                ("payment_ref", "TEXT NOT NULL DEFAULT ''"),
                ("payment_status", "TEXT NOT NULL DEFAULT 'Pending'"),
                ("razorpay_order_id", "TEXT NOT NULL DEFAULT ''"),
                ("razorpay_payment_id", "TEXT NOT NULL DEFAULT ''"),
                ("amount_paise", "INTEGER NOT NULL DEFAULT 0"),
                ("room_notified_at", "INTEGER NOT NULL DEFAULT 0"),
                ("room_notify_error", "TEXT NOT NULL DEFAULT ''"),
            ):
                if col_name not in r_cols:
                    conn.execute(f"ALTER TABLE tournament_registrations ADD COLUMN {col_name} {col_def}")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS slot_holds (
                    tournament_id INTEGER NOT NULL,
                    uid TEXT NOT NULL,
                    expires_at INTEGER NOT NULL,
                    created_at INTEGER NOT NULL,
                    PRIMARY KEY (tournament_id, uid)
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS blog_posts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    category TEXT NOT NULL DEFAULT 'Community',
                    summary TEXT NOT NULL,
                    image_url TEXT NOT NULL DEFAULT '',
                    created_at INTEGER NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS team_members (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    role TEXT NOT NULL,
                    division TEXT NOT NULL DEFAULT '',
                    bio TEXT NOT NULL DEFAULT '',
                    icon TEXT NOT NULL DEFAULT 'fas fa-gamepad',
                    photo_url TEXT NOT NULL DEFAULT '',
                    link_url TEXT NOT NULL DEFAULT '',
                    created_at INTEGER NOT NULL
                )
                """
            )
            tm_cols = {row[1] for row in conn.execute("PRAGMA table_info(team_members)").fetchall()}
            for col_name, col_def in (
                ("photo_url", "TEXT NOT NULL DEFAULT ''"),
                ("link_url", "TEXT NOT NULL DEFAULT ''"),
            ):
                if col_name not in tm_cols:
                    conn.execute(f"ALTER TABLE team_members ADD COLUMN {col_name} {col_def}")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS tournament_overlays (
                    overlay_key TEXT PRIMARY KEY,
                    payload_json TEXT NOT NULL,
                    updated_at INTEGER NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS newsletter_subscribers (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    email TEXT NOT NULL UNIQUE,
                    source TEXT NOT NULL DEFAULT '',
                    created_at INTEGER NOT NULL
                )
                """
            )

            was_fresh = conn.execute("SELECT COUNT(*) FROM site_settings").fetchone()[0] == 0
            for key, val in DEFAULT_SITE_SETTINGS.items():
                conn.execute(
                    "INSERT OR IGNORE INTO site_settings (key, value) VALUES (?, ?)",
                    (key, json.dumps(val)),
                )

            team_count = conn.execute("SELECT COUNT(*) FROM team_members").fetchone()[0]
            if was_fresh and team_count == 0:
                now = int(time.time() * 1000)
                for item in DEFAULT_TEAM_MEMBERS:
                    conn.execute(
                        """
                        INSERT INTO team_members (name, role, division, bio, icon, created_at)
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (item["name"], item["role"], item["division"], item["bio"], item["icon"], now),
                    )
            conn.commit()

    def upsert_member(self, uid: str, name: str, email: str = "", photo_url: str = "") -> None:
        now = int(time.time() * 1000)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO members (uid, name, email, photo_url, is_banned, created_at, last_seen_at)
                VALUES (?, ?, ?, ?, 0, ?, ?)
                ON CONFLICT(uid) DO UPDATE SET
                    name = excluded.name,
                    email = excluded.email,
                    photo_url = excluded.photo_url,
                    last_seen_at = excluded.last_seen_at
                """,
                (uid, name, email, photo_url, now, now),
            )
            conn.commit()

    def is_member_banned(self, uid: str) -> bool:
        with self._connect() as conn:
            row = conn.execute("SELECT is_banned FROM members WHERE uid = ?", (uid,)).fetchone()
        return bool(row and row["is_banned"])

    def list_members(self, limit: int = 200) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT uid, name, email, photo_url, is_banned, created_at, last_seen_at
                FROM members
                ORDER BY last_seen_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [
            {
                "uid": r["uid"],
                "name": r["name"],
                "email": r["email"],
                "photoURL": r["photo_url"],
                "isBanned": bool(r["is_banned"]),
                "createdAt": r["created_at"],
                "lastSeenAt": r["last_seen_at"],
            }
            for r in rows
        ]

    def set_member_banned(self, uid: str, banned: bool) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE members SET is_banned = ? WHERE uid = ?",
                (1 if banned else 0, uid),
            )
            conn.commit()
        return cur.rowcount > 0

    def insert_message(self, uid: str, name: str, text: str) -> Dict[str, Any]:
        now = int(time.time() * 1000)
        with self._connect() as conn:
            cursor = conn.execute(
                "INSERT INTO chat_messages (uid, name, text, created_at) VALUES (?, ?, ?, ?)",
                (uid, name, text, now),
            )
            conn.commit()
            msg_id = cursor.lastrowid
        return {"id": str(msg_id), "uid": uid, "name": name, "text": text, "createdAt": now}

    def get_recent_messages(self, limit: int = 80) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, uid, name, text, created_at FROM chat_messages ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        rows.reverse()
        return [
            {
                "id": str(r["id"]),
                "uid": r["uid"],
                "name": r["name"],
                "text": r["text"],
                "createdAt": r["created_at"],
            }
            for r in rows
        ]

    def delete_message(self, msg_id: str) -> bool:
        if not msg_id.isdigit():
            return False
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM chat_messages WHERE id = ?", (int(msg_id),))
            conn.commit()
        return cur.rowcount > 0

    def clear_messages(self) -> int:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM chat_messages")
            conn.commit()
        return cur.rowcount

    def get_site_settings(self) -> Dict[str, Any]:
        result = dict(DEFAULT_SITE_SETTINGS)
        with self._connect() as conn:
            rows = conn.execute("SELECT key, value FROM site_settings").fetchall()
        for row in rows:
            if row["key"] in result:
                try:
                    result[row["key"]] = json.loads(row["value"])
                except Exception:
                    result[row["key"]] = row["value"]
        return result

    def update_site_settings(self, updates: Dict[str, Any]) -> Dict[str, Any]:
        with self._connect() as conn:
            for key, val in updates.items():
                if key not in DEFAULT_SITE_SETTINGS:
                    continue
                conn.execute(
                    """
                    INSERT INTO site_settings (key, value) VALUES (?, ?)
                    ON CONFLICT(key) DO UPDATE SET value = excluded.value
                    """,
                    (key, json.dumps(val)),
                )
            conn.commit()
        return self.get_site_settings()

    def _active_holds_by_tournament(self, conn: sqlite3.Connection, now_ms: int) -> Dict[int, int]:
        rows = conn.execute(
            """
            SELECT h.tournament_id, COUNT(*) AS hold_count
            FROM slot_holds h
            LEFT JOIN tournament_registrations r
                ON r.tournament_id = h.tournament_id AND r.uid = h.uid
            WHERE h.expires_at > ? AND r.id IS NULL
            GROUP BY h.tournament_id
            """,
            (now_ms,),
        ).fetchall()
        return {int(row["tournament_id"]): int(row["hold_count"] or 0) for row in rows}

    def list_tournaments(self) -> List[Dict[str, Any]]:
        now = int(time.time() * 1000)
        with self._connect() as conn:
            holds_map = self._active_holds_by_tournament(conn, now)
            rows = conn.execute(
                """
                SELECT t.id, t.title, t.game, t.schedule, t.status, t.prize, t.register_url,
                       t.entry_fee, t.qr_code_url, t.max_slots, t.room_id_enc, t.room_password_enc,
                       t.room_release_at, t.room_released_at, t.created_at,
                       COALESCE(SUM(CASE WHEN r.status != 'Rejected' THEN 1 ELSE 0 END), 0) AS reg_count
                FROM tournaments t
                LEFT JOIN tournament_registrations r ON r.tournament_id = t.id
                GROUP BY t.id
                ORDER BY t.id DESC
                """
            ).fetchall()
        return [
            {
                "id": str(r["id"]),
                "title": r["title"],
                "game": r["game"],
                "schedule": r["schedule"],
                "status": r["status"],
                "prize": r["prize"],
                "registerUrl": r["register_url"],
                "entryFee": r["entry_fee"],
                "qrCodeUrl": r["qr_code_url"],
                "maxSlots": int(r["max_slots"] or 0),
                "registrationCount": int(r["reg_count"] or 0),
                "reservedCount": holds_map.get(int(r["id"]), 0),
                "hasRoomCredentials": bool(r["room_id_enc"] and r["room_password_enc"]),
                "roomReleaseAt": int(r["room_release_at"] or 0),
                "roomReleasedAt": int(r["room_released_at"] or 0),
                "createdAt": r["created_at"],
            }
            for r in rows
        ]

    def get_tournament(self, tournament_id: str) -> Optional[Dict[str, Any]]:
        if not tournament_id.isdigit():
            return None
        tid = int(tournament_id)
        now = int(time.time() * 1000)
        with self._connect() as conn:
            holds_map = self._active_holds_by_tournament(conn, now)
            r = conn.execute(
                """
                SELECT t.id, t.title, t.game, t.schedule, t.status, t.prize, t.register_url,
                       t.entry_fee, t.qr_code_url, t.max_slots, t.room_id_enc, t.room_password_enc,
                       t.room_release_at, t.room_released_at, t.created_at,
                       COALESCE(SUM(CASE WHEN r.status != 'Rejected' THEN 1 ELSE 0 END), 0) AS reg_count
                FROM tournaments t
                LEFT JOIN tournament_registrations r ON r.tournament_id = t.id
                WHERE t.id = ?
                GROUP BY t.id
                """,
                (tid,),
            ).fetchone()
        if not r:
            return None
        return {
            "id": str(r["id"]),
            "title": r["title"],
            "game": r["game"],
            "schedule": r["schedule"],
            "status": r["status"],
            "prize": r["prize"],
            "registerUrl": r["register_url"],
            "entryFee": r["entry_fee"],
            "qrCodeUrl": r["qr_code_url"],
            "maxSlots": int(r["max_slots"] or 0),
            "registrationCount": int(r["reg_count"] or 0),
            "reservedCount": holds_map.get(tid, 0),
            "hasRoomCredentials": bool(r["room_id_enc"] and r["room_password_enc"]),
            "roomReleaseAt": int(r["room_release_at"] or 0),
            "roomReleasedAt": int(r["room_released_at"] or 0),
            "createdAt": r["created_at"],
        }

    def create_tournament(
        self,
        title: str,
        game: str,
        schedule: str = "",
        status_label: str = "Upcoming",
        prize: str = "",
        register_url: str = "",
        max_slots: int = 0,
        entry_fee: str = "",
        qr_code_url: str = "",
    ) -> Dict[str, Any]:
        now = int(time.time() * 1000)
        slots = max(0, int(max_slots or 0))
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO tournaments (title, game, schedule, status, prize, register_url, entry_fee, qr_code_url, max_slots, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (title, game, schedule, status_label, prize, register_url, entry_fee, qr_code_url, slots, now),
            )
            conn.commit()
            tid = cur.lastrowid
        return {
            "id": str(tid),
            "title": title,
            "game": game,
            "schedule": schedule,
            "status": status_label,
            "prize": prize,
            "registerUrl": register_url,
            "entryFee": entry_fee,
            "qrCodeUrl": qr_code_url,
            "maxSlots": slots,
            "registrationCount": 0,
            "reservedCount": 0,
            "hasRoomCredentials": False,
            "roomReleaseAt": 0,
            "roomReleasedAt": 0,
            "createdAt": now,
        }

    def set_tournament_room_credentials(
        self,
        tournament_id: str,
        room_id_enc: str,
        room_password_enc: str,
        release_at_ms: int,
        reset_notifications: bool = True,
    ) -> Optional[Dict[str, Any]]:
        if not tournament_id.isdigit():
            return None
        tid = int(tournament_id)
        now = int(time.time() * 1000)
        rel_at = max(0, int(release_at_ms or 0))
        with self._connect() as conn:
            cur = conn.execute(
                """
                UPDATE tournaments
                SET room_id_enc = ?, room_password_enc = ?, room_release_at = ?,
                    room_updated_at = ?, room_released_at = CASE WHEN ? = 1 THEN 0 ELSE room_released_at END
                WHERE id = ?
                """,
                (room_id_enc, room_password_enc, rel_at, now, 1 if reset_notifications else 0, tid),
            )
            if cur.rowcount == 0:
                return None
            if reset_notifications:
                conn.execute(
                    "UPDATE tournament_registrations SET room_notified_at = 0, room_notify_error = '' WHERE tournament_id = ?",
                    (tid,),
                )
            conn.commit()
        return self.get_tournament_room_secret(tournament_id)

    def get_tournament_room_secret(self, tournament_id: str) -> Optional[Dict[str, Any]]:
        if not tournament_id.isdigit():
            return None
        with self._connect() as conn:
            r = conn.execute(
                """
                SELECT id, title, game, schedule, status, room_id_enc, room_password_enc,
                       room_release_at, room_updated_at, room_released_at
                FROM tournaments WHERE id = ?
                """,
                (int(tournament_id),),
            ).fetchone()
        if not r:
            return None
        return {
            "id": str(r["id"]),
            "title": r["title"],
            "game": r["game"],
            "schedule": r["schedule"],
            "status": r["status"],
            "roomIdEnc": r["room_id_enc"],
            "roomPasswordEnc": r["room_password_enc"],
            "roomReleaseAt": int(r["room_release_at"] or 0),
            "roomUpdatedAt": int(r["room_updated_at"] or 0),
            "roomReleasedAt": int(r["room_released_at"] or 0),
        }

    def list_tournament_room_secrets(self) -> Dict[str, Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, title, game, schedule, status, room_id_enc, room_password_enc,
                       room_release_at, room_updated_at, room_released_at
                FROM tournaments
                """
            ).fetchall()
        return {
            str(r["id"]): {
                "id": str(r["id"]),
                "title": r["title"],
                "game": r["game"],
                "schedule": r["schedule"],
                "status": r["status"],
                "roomIdEnc": r["room_id_enc"],
                "roomPasswordEnc": r["room_password_enc"],
                "roomReleaseAt": int(r["room_release_at"] or 0),
                "roomUpdatedAt": int(r["room_updated_at"] or 0),
                "roomReleasedAt": int(r["room_released_at"] or 0),
            }
            for r in rows
        }

    def list_tournaments_due_for_room_release(self, now_ms: int) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, title, game, schedule, status, room_id_enc, room_password_enc,
                       room_release_at, room_updated_at, room_released_at
                FROM tournaments
                WHERE room_id_enc != '' AND room_password_enc != ''
                  AND room_release_at > 0 AND room_release_at <= ?
                """,
                (int(now_ms),),
            ).fetchall()
        return [
            {
                "id": str(r["id"]),
                "title": r["title"],
                "game": r["game"],
                "schedule": r["schedule"],
                "status": r["status"],
                "roomIdEnc": r["room_id_enc"],
                "roomPasswordEnc": r["room_password_enc"],
                "roomReleaseAt": int(r["room_release_at"] or 0),
                "roomUpdatedAt": int(r["room_updated_at"] or 0),
                "roomReleasedAt": int(r["room_released_at"] or 0),
            }
            for r in rows
        ]

    def mark_tournament_room_released(self, tournament_id: str, released_at_ms: int) -> None:
        if not tournament_id.isdigit():
            return
        with self._connect() as conn:
            conn.execute(
                "UPDATE tournaments SET room_released_at = ? WHERE id = ? AND room_released_at = 0",
                (int(released_at_ms), int(tournament_id)),
            )
            conn.commit()

    def update_tournament_status(self, tournament_id: str, status_label: str) -> bool:
        if not tournament_id.isdigit():
            return False
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE tournaments SET status = ? WHERE id = ?",
                (status_label, int(tournament_id)),
            )
            conn.commit()
        return cur.rowcount > 0

    def delete_tournament(self, tournament_id: str) -> bool:
        if not tournament_id.isdigit():
            return False
        with self._connect() as conn:
            conn.execute("DELETE FROM slot_holds WHERE tournament_id = ?", (int(tournament_id),))
            conn.execute("DELETE FROM tournament_registrations WHERE tournament_id = ?", (int(tournament_id),))
            conn.execute("DELETE FROM tournament_overlays WHERE overlay_key = ?", (str(tournament_id),))
            cur = conn.execute("DELETE FROM tournaments WHERE id = ?", (int(tournament_id),))
            conn.commit()
        return cur.rowcount > 0

    def reserve_slot_hold(
        self, tournament_id: str, uid: str, ttl_ms: int = SLOT_HOLD_TTL_MS
    ) -> Dict[str, Any]:
        if not tournament_id.isdigit():
            raise TournamentNotFoundError("Tournament not found.")
        tid = int(tournament_id)
        now = int(time.time() * 1000)
        expires_at = now + max(1000, int(ttl_ms))
        with self._connect() as conn:
            conn.isolation_level = None
            conn.execute("BEGIN IMMEDIATE")
            try:
                t_row = conn.execute(
                    "SELECT id, status, max_slots FROM tournaments WHERE id = ?",
                    (tid,),
                ).fetchone()
                if not t_row:
                    raise TournamentNotFoundError("Tournament not found.")
                if (t_row["status"] or "").strip().lower() != "open":
                    raise TournamentClosedError(
                        f"Registration is closed (current status: {t_row['status'] or 'Upcoming'})."
                    )
                if conn.execute(
                    "SELECT 1 FROM tournament_registrations WHERE tournament_id = ? AND uid = ?",
                    (tid, uid),
                ).fetchone():
                    raise DuplicateRegistrationError("You have already registered for this tournament.")

                conn.execute("DELETE FROM slot_holds WHERE expires_at <= ?", (now,))
                max_slots = int(t_row["max_slots"] or 0)
                if max_slots > 0:
                    active_regs = conn.execute(
                        "SELECT COUNT(*) FROM tournament_registrations WHERE tournament_id = ? AND status != 'Rejected'",
                        (tid,),
                    ).fetchone()[0]
                    other_holds = conn.execute(
                        "SELECT COUNT(*) FROM slot_holds WHERE tournament_id = ? AND uid != ? AND expires_at > ?",
                        (tid, uid, now),
                    ).fetchone()[0]
                    if (active_regs + other_holds) >= max_slots:
                        raise SlotFullError(
                            "All slots are currently booked or reserved by players completing payment."
                        )

                conn.execute(
                    """
                    INSERT INTO slot_holds (tournament_id, uid, expires_at, created_at)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(tournament_id, uid) DO UPDATE SET expires_at = excluded.expires_at
                    """,
                    (tid, uid, expires_at, now),
                )
                conn.commit()
            except Exception:
                conn.rollback()
                raise
        return {"tournamentId": str(tid), "uid": uid, "expiresAt": expires_at}

    def release_slot_hold(self, tournament_id: str, uid: str) -> None:
        if not tournament_id.isdigit():
            return
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM slot_holds WHERE tournament_id = ? AND uid = ?",
                (int(tournament_id), uid),
            )
            conn.commit()

    _REG_SELECT = (
        "id, tournament_id, tournament_title, game, uid, user_name, user_email, "
        "team_name, captain_ign, in_game_id, squad_players, contact, payment_ref, "
        "payment_status, razorpay_order_id, razorpay_payment_id, amount_paise, status, "
        "room_notified_at, room_notify_error, created_at"
    )

    def _row_to_registration(self, r: sqlite3.Row) -> Dict[str, Any]:
        return {
            "id": str(r["id"]),
            "tournamentId": str(r["tournament_id"]),
            "tournamentTitle": r["tournament_title"],
            "game": r["game"],
            "uid": r["uid"],
            "userName": r["user_name"],
            "userEmail": r["user_email"],
            "teamName": r["team_name"],
            "captainIgn": r["captain_ign"],
            "inGameId": r["in_game_id"],
            "squadPlayers": r["squad_players"],
            "contact": r["contact"],
            "paymentRef": r["payment_ref"],
            "paymentStatus": r["payment_status"],
            "razorpayOrderId": r["razorpay_order_id"],
            "razorpayPaymentId": r["razorpay_payment_id"],
            "amountPaise": int(r["amount_paise"] or 0),
            "status": r["status"],
            "roomNotifiedAt": int(r["room_notified_at"] or 0),
            "roomNotifyError": r["room_notify_error"] or "",
            "createdAt": r["created_at"],
        }

    def get_registration_by_id(self, reg_id: str) -> Optional[Dict[str, Any]]:
        if not reg_id.isdigit():
            return None
        with self._connect() as conn:
            r = conn.execute(
                f"SELECT {self._REG_SELECT} FROM tournament_registrations WHERE id = ?",
                (int(reg_id),),
            ).fetchone()
        return self._row_to_registration(r) if r else None

    def get_user_registration(self, tournament_id: str, uid: str) -> Optional[Dict[str, Any]]:
        if not tournament_id.isdigit():
            return None
        with self._connect() as conn:
            r = conn.execute(
                f"SELECT {self._REG_SELECT} FROM tournament_registrations WHERE tournament_id = ? AND uid = ?",
                (int(tournament_id), uid),
            ).fetchone()
        return self._row_to_registration(r) if r else None

    def create_registration(
        self,
        tournament_id: str,
        tournament_title: str,
        game: str,
        uid: str,
        user_name: str,
        user_email: str,
        team_name: str,
        captain_ign: str,
        in_game_id: str,
        squad_players: str = "",
        contact: str = "",
        payment_ref: str = "",
        payment_status: str = "Pending",
        razorpay_order_id: str = "",
        razorpay_payment_id: str = "",
        amount_paise: int = 0,
        status_label: str = "Pending",
    ) -> Dict[str, Any]:
        if not str(tournament_id).isdigit():
            raise TournamentNotFoundError("Tournament not found.")
        now = int(time.time() * 1000)
        tid = int(tournament_id)
        amt = max(0, int(amount_paise or 0))
        with self._connect() as conn:
            conn.isolation_level = None
            conn.execute("BEGIN IMMEDIATE")
            try:
                t_row = conn.execute(
                    "SELECT id, status, max_slots FROM tournaments WHERE id = ?",
                    (tid,),
                ).fetchone()
                if not t_row:
                    raise TournamentNotFoundError("Tournament not found.")
                if (t_row["status"] or "").strip().lower() != "open":
                    raise TournamentClosedError(
                        f"Registration is closed (current status: {t_row['status'] or 'Upcoming'})."
                    )
                if conn.execute(
                    "SELECT 1 FROM tournament_registrations WHERE tournament_id = ? AND uid = ?",
                    (tid, uid),
                ).fetchone():
                    raise DuplicateRegistrationError("You have already registered for this tournament.")

                conn.execute("DELETE FROM slot_holds WHERE expires_at <= ?", (now,))
                conn.execute("DELETE FROM slot_holds WHERE tournament_id = ? AND uid = ?", (tid, uid))

                max_slots = int(t_row["max_slots"] or 0)
                if max_slots > 0:
                    active_regs = conn.execute(
                        "SELECT COUNT(*) FROM tournament_registrations WHERE tournament_id = ? AND status != 'Rejected'",
                        (tid,),
                    ).fetchone()[0]
                    other_holds = conn.execute(
                        "SELECT COUNT(*) FROM slot_holds WHERE tournament_id = ? AND expires_at > ?",
                        (tid, now),
                    ).fetchone()[0]
                    if (active_regs + other_holds) >= max_slots:
                        raise SlotFullError("This tournament is full. All slots have been claimed.")

                cur = conn.execute(
                    """
                    INSERT INTO tournament_registrations (
                        tournament_id, tournament_title, game, uid, user_name, user_email,
                        team_name, captain_ign, in_game_id, squad_players, contact, payment_ref,
                        payment_status, razorpay_order_id, razorpay_payment_id, amount_paise, status, created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        tid,
                        tournament_title,
                        game,
                        uid,
                        user_name,
                        user_email,
                        team_name,
                        captain_ign,
                        in_game_id,
                        squad_players,
                        contact,
                        payment_ref,
                        payment_status,
                        razorpay_order_id,
                        razorpay_payment_id,
                        amt,
                        status_label,
                        now,
                    ),
                )
                conn.commit()
                rid = cur.lastrowid
            except Exception:
                conn.rollback()
                raise
        return {
            "id": str(rid),
            "tournamentId": str(tid),
            "tournamentTitle": tournament_title,
            "game": game,
            "uid": uid,
            "userName": user_name,
            "userEmail": user_email,
            "teamName": team_name,
            "captainIgn": captain_ign,
            "inGameId": in_game_id,
            "squadPlayers": squad_players,
            "contact": contact,
            "paymentRef": payment_ref,
            "paymentStatus": payment_status,
            "razorpayOrderId": razorpay_order_id,
            "razorpayPaymentId": razorpay_payment_id,
            "amountPaise": amt,
            "status": status_label,
            "roomNotifiedAt": 0,
            "roomNotifyError": "",
            "createdAt": now,
        }

    def list_registrations_for_room_dispatch(
        self, tournament_id: str, only_unnotified: bool = True
    ) -> List[Dict[str, Any]]:
        if not tournament_id.isdigit():
            return []
        query = (
            f"SELECT {self._REG_SELECT} FROM tournament_registrations "
            "WHERE tournament_id = ? AND status = 'Approved'"
        )
        if only_unnotified:
            query += " AND room_notified_at = 0"
        query += " ORDER BY id ASC"
        with self._connect() as conn:
            rows = conn.execute(query, (int(tournament_id),)).fetchall()
        return [self._row_to_registration(r) for r in rows]

    def mark_registration_room_notification(
        self, reg_id: str, notified_at_ms: int, error: str = ""
    ) -> None:
        if not reg_id.isdigit():
            return
        with self._connect() as conn:
            conn.execute(
                "UPDATE tournament_registrations SET room_notified_at = ?, room_notify_error = ? WHERE id = ?",
                (max(0, int(notified_at_ms or 0)), (error or "")[:240], int(reg_id)),
            )
            conn.commit()

    def list_user_registrations(self, uid: str) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT {self._REG_SELECT} FROM tournament_registrations WHERE uid = ? ORDER BY id DESC",
                (uid,),
            ).fetchall()
        return [self._row_to_registration(r) for r in rows]

    def list_registrations(
        self, tournament_id: Optional[str] = None, limit: int = 200
    ) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            if tournament_id and tournament_id.isdigit():
                rows = conn.execute(
                    f"SELECT {self._REG_SELECT} FROM tournament_registrations WHERE tournament_id = ? ORDER BY id DESC LIMIT ?",
                    (int(tournament_id), limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    f"SELECT {self._REG_SELECT} FROM tournament_registrations ORDER BY id DESC LIMIT ?",
                    (limit,),
                ).fetchall()
        return [self._row_to_registration(r) for r in rows]

    def update_registration_status(self, reg_id: str, status_label: str) -> bool:
        if not reg_id.isdigit():
            return False
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE tournament_registrations SET status = ? WHERE id = ?",
                (status_label, int(reg_id)),
            )
            conn.commit()
        return cur.rowcount > 0

    def delete_registration(self, reg_id: str) -> bool:
        if not reg_id.isdigit():
            return False
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM tournament_registrations WHERE id = ?", (int(reg_id),))
            conn.commit()
        return cur.rowcount > 0

    def list_blog_posts(self) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, title, category, summary, image_url, created_at FROM blog_posts ORDER BY id DESC"
            ).fetchall()
        return [
            {
                "id": str(r["id"]),
                "title": r["title"],
                "category": r["category"],
                "summary": r["summary"],
                "imageUrl": r["image_url"],
                "createdAt": r["created_at"],
            }
            for r in rows
        ]

    def create_blog_post(
        self, title: str, category: str, summary: str, image_url: str = ""
    ) -> Dict[str, Any]:
        now = int(time.time() * 1000)
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO blog_posts (title, category, summary, image_url, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (title, category, summary, image_url, now),
            )
            conn.commit()
            pid = cur.lastrowid
        return {
            "id": str(pid),
            "title": title,
            "category": category,
            "summary": summary,
            "imageUrl": image_url,
            "createdAt": now,
        }

    def delete_blog_post(self, post_id: str) -> bool:
        if not post_id.isdigit():
            return False
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM blog_posts WHERE id = ?", (int(post_id),))
            conn.commit()
        return cur.rowcount > 0

    def list_team_members(self) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, name, role, division, bio, icon, photo_url, link_url, created_at FROM team_members ORDER BY id ASC"
            ).fetchall()
        return [
            {
                "id": str(r["id"]),
                "name": r["name"],
                "role": r["role"],
                "division": r["division"],
                "bio": r["bio"],
                "icon": r["icon"],
                "photoUrl": r["photo_url"],
                "linkUrl": r["link_url"],
                "createdAt": r["created_at"],
            }
            for r in rows
        ]

    def create_team_member(
        self,
        name: str,
        role: str,
        division: str = "",
        bio: str = "",
        icon: str = "fas fa-gamepad",
        photo_url: str = "",
        link_url: str = "",
    ) -> Dict[str, Any]:
        now = int(time.time() * 1000)
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO team_members (name, role, division, bio, icon, photo_url, link_url, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (name, role, division, bio, icon, photo_url, link_url, now),
            )
            conn.commit()
            mid = cur.lastrowid
        return {
            "id": str(mid),
            "name": name,
            "role": role,
            "division": division,
            "bio": bio,
            "icon": icon,
            "photoUrl": photo_url,
            "linkUrl": link_url,
            "createdAt": now,
        }

    def update_team_member(
        self,
        member_id: str,
        name: str,
        role: str,
        division: str = "",
        bio: str = "",
        icon: str = "fas fa-gamepad",
        photo_url: str = "",
        link_url: str = "",
    ) -> Optional[Dict[str, Any]]:
        if not member_id.isdigit():
            return None
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, created_at FROM team_members WHERE id = ?",
                (int(member_id),),
            ).fetchone()
            if not row:
                return None
            conn.execute(
                """
                UPDATE team_members
                SET name = ?, role = ?, division = ?, bio = ?, icon = ?, photo_url = ?, link_url = ?
                WHERE id = ?
                """,
                (name, role, division, bio, icon, photo_url, link_url, int(member_id)),
            )
            conn.commit()
        return {
            "id": str(row["id"]),
            "name": name,
            "role": role,
            "division": division,
            "bio": bio,
            "icon": icon,
            "photoUrl": photo_url,
            "linkUrl": link_url,
            "createdAt": row["created_at"],
        }

    def delete_team_member(self, member_id: str) -> bool:
        if not member_id.isdigit():
            return False
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM team_members WHERE id = ?", (int(member_id),))
            conn.commit()
        return cur.rowcount > 0

    def get_overlay_state(self, overlay_key: str) -> Dict[str, Any]:
        key = str(overlay_key or "default").strip() or "default"
        with self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json, updated_at FROM tournament_overlays WHERE overlay_key = ?",
                (key,),
            ).fetchone()
        if row:
            try:
                parsed = json.loads(row["payload_json"])
                if isinstance(parsed, dict):
                    parsed["updatedAt"] = int(row["updated_at"] or parsed.get("updatedAt") or 0)
                    return parsed
            except (TypeError, ValueError):
                pass
        return {
            "tournamentId": key,
            "title": "ESPORTS CUP",
            "subtitle": "STANDINGS",
            "matchLabel": "LIVE MATCH",
            "game": "BGMI",
            "scene": "standings",
            "theme": "transparent",
            "visible": False,
            "ticker": "UNITE ESPORTS COMMUNITY · WWW.UEC.PAGES.DEV",
            "countdownSeconds": 300,
            "countdownEndsAt": 0,
            "sceneToggles": {
                "starting": True,
                "standings": True,
                "hud": True,
                "paused": True,
                "brb": True,
                "winner": True,
                "ended": True,
            },
            "customLinks": [],
            "lowerThirdTitle": "",
            "lowerThirdText": "",
            "lowerThirdExpiresAt": 0,
            "rows": [],
            "updatedAt": 0,
        }

    def set_overlay_state(self, overlay_key: str, state_data: Dict[str, Any]) -> Dict[str, Any]:
        key = str(overlay_key or "default").strip() or "default"
        now = int(time.time() * 1000)
        payload = {**state_data, "tournamentId": key, "updatedAt": now}
        encoded = json.dumps(payload, ensure_ascii=False)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO tournament_overlays (overlay_key, payload_json, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(overlay_key) DO UPDATE SET
                    payload_json = excluded.payload_json,
                    updated_at = excluded.updated_at
                """,
                (key, encoded, now),
            )
            conn.commit()
        return payload

    def subscribe_newsletter(self, email: str, source: str = "") -> Dict[str, Any]:
        clean_email = email.strip().lower()[:120]
        now = int(time.time() * 1000)
        with self._connect() as conn:
            existing = conn.execute(
                "SELECT id, email, source, created_at FROM newsletter_subscribers WHERE email = ?",
                (clean_email,),
            ).fetchone()
            if existing:
                return {
                    "id": str(existing["id"]),
                    "email": existing["email"],
                    "source": existing["source"],
                    "createdAt": existing["created_at"],
                }
            cur = conn.execute(
                "INSERT INTO newsletter_subscribers (email, source, created_at) VALUES (?, ?, ?)",
                (clean_email, source.strip()[:60], now),
            )
            conn.commit()
            sub_id = cur.lastrowid
        return {"id": str(sub_id), "email": clean_email, "source": source.strip()[:60], "createdAt": now}

    def list_newsletter_subscribers(self, limit: int = 200) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, email, source, created_at FROM newsletter_subscribers ORDER BY created_at DESC, id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [
            {
                "id": str(row["id"]),
                "email": row["email"],
                "source": row["source"],
                "createdAt": row["created_at"],
            }
            for row in rows
        ]

    def delete_newsletter_subscriber(self, sub_id: str) -> bool:
        if not str(sub_id).isdigit():
            return False
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM newsletter_subscribers WHERE id = ?", (int(sub_id),))
            conn.commit()
        return cur.rowcount > 0

    def get_stats(self) -> Dict[str, int]:
        with self._connect() as conn:
            members_count = conn.execute("SELECT COUNT(*) FROM members").fetchone()[0]
            banned_count = conn.execute("SELECT COUNT(*) FROM members WHERE is_banned = 1").fetchone()[0]
            messages_count = conn.execute("SELECT COUNT(*) FROM chat_messages").fetchone()[0]
            tournaments_count = conn.execute("SELECT COUNT(*) FROM tournaments").fetchone()[0]
            registrations_count = conn.execute("SELECT COUNT(*) FROM tournament_registrations").fetchone()[0]
            blog_count = conn.execute("SELECT COUNT(*) FROM blog_posts").fetchone()[0]
            team_count = conn.execute("SELECT COUNT(*) FROM team_members").fetchone()[0]
        return {
            "membersCount": members_count,
            "bannedCount": banned_count,
            "messagesCount": messages_count,
            "tournamentsCount": tournaments_count,
            "registrationsCount": registrations_count,
            "blogCount": blog_count,
            "teamCount": team_count,
        }
