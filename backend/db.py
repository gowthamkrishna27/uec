import json
import sqlite3
import time
from pathlib import Path
from typing import Any, Dict, List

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
    "discordUrl": "#",
    "instagramUrl": "https://www.instagram.com/uniteesportscommunity/",
    "youtubeUrl": "https://www.youtube.com/@uniteesportscommunity",
    "chatEnabled": True,
    "announcement": "",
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
                    created_at INTEGER NOT NULL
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
                    created_at INTEGER NOT NULL
                )
                """
            )

            for key, val in DEFAULT_SITE_SETTINGS.items():
                conn.execute(
                    "INSERT OR IGNORE INTO site_settings (key, value) VALUES (?, ?)",
                    (key, json.dumps(val)),
                )

            team_count = conn.execute("SELECT COUNT(*) FROM team_members").fetchone()[0]
            if team_count == 0:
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

    def list_tournaments(self) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, title, game, schedule, status, prize, register_url, created_at FROM tournaments ORDER BY id DESC"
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
                "createdAt": r["created_at"],
            }
            for r in rows
        ]

    def create_tournament(
        self,
        title: str,
        game: str,
        schedule: str = "",
        status_label: str = "Upcoming",
        prize: str = "",
        register_url: str = "",
    ) -> Dict[str, Any]:
        now = int(time.time() * 1000)
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO tournaments (title, game, schedule, status, prize, register_url, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (title, game, schedule, status_label, prize, register_url, now),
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
            "createdAt": now,
        }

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
            cur = conn.execute("DELETE FROM tournaments WHERE id = ?", (int(tournament_id),))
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
                "SELECT id, name, role, division, bio, icon, created_at FROM team_members ORDER BY id ASC"
            ).fetchall()
        return [
            {
                "id": str(r["id"]),
                "name": r["name"],
                "role": r["role"],
                "division": r["division"],
                "bio": r["bio"],
                "icon": r["icon"],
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
    ) -> Dict[str, Any]:
        now = int(time.time() * 1000)
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO team_members (name, role, division, bio, icon, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (name, role, division, bio, icon, now),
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
            "createdAt": now,
        }

    def delete_team_member(self, member_id: str) -> bool:
        if not member_id.isdigit():
            return False
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM team_members WHERE id = ?", (int(member_id),))
            conn.commit()
        return cur.rowcount > 0

    def get_stats(self) -> Dict[str, int]:
        with self._connect() as conn:
            members_count = conn.execute("SELECT COUNT(*) FROM members").fetchone()[0]
            banned_count = conn.execute("SELECT COUNT(*) FROM members WHERE is_banned = 1").fetchone()[0]
            messages_count = conn.execute("SELECT COUNT(*) FROM chat_messages").fetchone()[0]
            tournaments_count = conn.execute("SELECT COUNT(*) FROM tournaments").fetchone()[0]
            blog_count = conn.execute("SELECT COUNT(*) FROM blog_posts").fetchone()[0]
            team_count = conn.execute("SELECT COUNT(*) FROM team_members").fetchone()[0]
        return {
            "membersCount": members_count,
            "bannedCount": banned_count,
            "messagesCount": messages_count,
            "tournamentsCount": tournaments_count,
            "blogCount": blog_count,
            "teamCount": team_count,
        }
