import time
from typing import Any, Dict, List

import firebase_admin
from firebase_admin import firestore

from .db import DEFAULT_SITE_SETTINGS, DEFAULT_TEAM_MEMBERS


class FirestoreStore:
    backend_name = "firestore"

    def __init__(self, fb_app: firebase_admin.App) -> None:
        self.client = firestore.client(app=fb_app)

    def init(self) -> None:
        # Verify Firestore connection & seed initial site settings + team cards if missing
        settings_ref = self.client.collection("site_settings").document("public")
        snap = settings_ref.get()
        if not snap.exists:
            settings_ref.set(dict(DEFAULT_SITE_SETTINGS))

        team_col = self.client.collection("team_members")
        existing_team = list(team_col.limit(1).stream())
        if not existing_team:
            now = int(time.time() * 1000)
            for idx, item in enumerate(DEFAULT_TEAM_MEMBERS):
                team_col.add(
                    {
                        "name": item["name"],
                        "role": item["role"],
                        "division": item["division"],
                        "bio": item["bio"],
                        "icon": item["icon"],
                        "createdAt": now + idx,
                    }
                )

    def upsert_member(self, uid: str, name: str, email: str = "", photo_url: str = "") -> None:
        now = int(time.time() * 1000)
        ref = self.client.collection("members").document(uid)
        snap = ref.get()
        if snap.exists:
            ref.update(
                {
                    "name": name,
                    "email": email,
                    "photoURL": photo_url,
                    "lastSeenAt": now,
                }
            )
        else:
            ref.set(
                {
                    "uid": uid,
                    "name": name,
                    "email": email,
                    "photoURL": photo_url,
                    "isBanned": False,
                    "createdAt": now,
                    "lastSeenAt": now,
                }
            )

    def is_member_banned(self, uid: str) -> bool:
        snap = self.client.collection("members").document(uid).get()
        if not snap.exists:
            return False
        data = snap.to_dict() or {}
        return bool(data.get("isBanned", False))

    def list_members(self, limit: int = 200) -> List[Dict[str, Any]]:
        docs = (
            self.client.collection("members")
            .order_by("lastSeenAt", direction=firestore.Query.DESCENDING)
            .limit(limit)
            .stream()
        )
        items: List[Dict[str, Any]] = []
        for doc in docs:
            d = doc.to_dict() or {}
            items.append(
                {
                    "uid": d.get("uid", doc.id),
                    "name": d.get("name", "UEC Member"),
                    "email": d.get("email", ""),
                    "photoURL": d.get("photoURL", ""),
                    "isBanned": bool(d.get("isBanned", False)),
                    "createdAt": d.get("createdAt", 0),
                    "lastSeenAt": d.get("lastSeenAt", 0),
                }
            )
        return items

    def set_member_banned(self, uid: str, banned: bool) -> bool:
        ref = self.client.collection("members").document(uid)
        if not ref.get().exists:
            return False
        ref.update({"isBanned": bool(banned)})
        return True

    def insert_message(self, uid: str, name: str, text: str) -> Dict[str, Any]:
        now = int(time.time() * 1000)
        payload = {"uid": uid, "name": name, "text": text, "createdAt": now}
        _, doc_ref = self.client.collection("chat_messages").add(payload)
        return {"id": doc_ref.id, **payload}

    def get_recent_messages(self, limit: int = 80) -> List[Dict[str, Any]]:
        docs = (
            self.client.collection("chat_messages")
            .order_by("createdAt", direction=firestore.Query.DESCENDING)
            .limit(limit)
            .stream()
        )
        items: List[Dict[str, Any]] = []
        for doc in docs:
            d = doc.to_dict() or {}
            items.append(
                {
                    "id": doc.id,
                    "uid": d.get("uid", ""),
                    "name": d.get("name", "UEC Member"),
                    "text": d.get("text", ""),
                    "createdAt": d.get("createdAt", 0),
                }
            )
        items.reverse()
        return items

    def delete_message(self, msg_id: str) -> bool:
        ref = self.client.collection("chat_messages").document(msg_id)
        if not ref.get().exists:
            return False
        ref.delete()
        return True

    def clear_messages(self) -> int:
        docs = list(self.client.collection("chat_messages").stream())
        for doc in docs:
            doc.reference.delete()
        return len(docs)

    def get_site_settings(self) -> Dict[str, Any]:
        result = dict(DEFAULT_SITE_SETTINGS)
        snap = self.client.collection("site_settings").document("public").get()
        if snap.exists:
            data = snap.to_dict() or {}
            for key in DEFAULT_SITE_SETTINGS:
                if key in data:
                    result[key] = data[key]
        return result

    def update_site_settings(self, updates: Dict[str, Any]) -> Dict[str, Any]:
        clean = {k: v for k, v in updates.items() if k in DEFAULT_SITE_SETTINGS}
        if clean:
            self.client.collection("site_settings").document("public").set(clean, merge=True)
        return self.get_site_settings()

    def _registration_counts_by_tournament(self) -> Dict[str, int]:
        counts: Dict[str, int] = {}
        for doc in self.client.collection("tournament_registrations").stream():
            d = doc.to_dict() or {}
            if d.get("status", "Pending") == "Rejected":
                continue
            tid = str(d.get("tournamentId", ""))
            if tid:
                counts[tid] = counts.get(tid, 0) + 1
        return counts

    def list_tournaments(self) -> List[Dict[str, Any]]:
        counts = self._registration_counts_by_tournament()
        docs = (
            self.client.collection("tournaments")
            .order_by("createdAt", direction=firestore.Query.DESCENDING)
            .stream()
        )
        items: List[Dict[str, Any]] = []
        for doc in docs:
            d = doc.to_dict() or {}
            items.append(
                {
                    "id": doc.id,
                    "title": d.get("title", ""),
                    "game": d.get("game", ""),
                    "schedule": d.get("schedule", ""),
                    "status": d.get("status", "Upcoming"),
                    "prize": d.get("prize", ""),
                    "registerUrl": d.get("registerUrl", ""),
                    "entryFee": d.get("entryFee", ""),
                    "qrCodeUrl": d.get("qrCodeUrl", ""),
                    "maxSlots": int(d.get("maxSlots", 0) or 0),
                    "registrationCount": counts.get(doc.id, 0),
                    "createdAt": d.get("createdAt", 0),
                }
            )
        return items

    def get_tournament(self, tournament_id: str) -> Optional[Dict[str, Any]]:
        snap = self.client.collection("tournaments").document(tournament_id).get()
        if not snap.exists:
            return None
        d = snap.to_dict() or {}
        reg_docs = (
            self.client.collection("tournament_registrations")
            .where("tournamentId", "==", tournament_id)
            .stream()
        )
        reg_count = sum(1 for r in reg_docs if (r.to_dict() or {}).get("status", "Pending") != "Rejected")
        return {
            "id": snap.id,
            "title": d.get("title", ""),
            "game": d.get("game", ""),
            "schedule": d.get("schedule", ""),
            "status": d.get("status", "Upcoming"),
            "prize": d.get("prize", ""),
            "registerUrl": d.get("registerUrl", ""),
            "entryFee": d.get("entryFee", ""),
            "qrCodeUrl": d.get("qrCodeUrl", ""),
            "maxSlots": int(d.get("maxSlots", 0) or 0),
            "registrationCount": reg_count,
            "createdAt": d.get("createdAt", 0),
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
        payload = {
            "title": title,
            "game": game,
            "schedule": schedule,
            "status": status_label,
            "prize": prize,
            "registerUrl": register_url,
            "entryFee": entry_fee,
            "qrCodeUrl": qr_code_url,
            "maxSlots": slots,
            "createdAt": now,
        }
        _, doc_ref = self.client.collection("tournaments").add(payload)
        return {"id": doc_ref.id, **payload, "registrationCount": 0}

    def update_tournament_status(self, tournament_id: str, status_label: str) -> bool:
        ref = self.client.collection("tournaments").document(tournament_id)
        if not ref.get().exists:
            return False
        ref.update({"status": status_label})
        return True

    def delete_tournament(self, tournament_id: str) -> bool:
        ref = self.client.collection("tournaments").document(tournament_id)
        if not ref.get().exists:
            return False
        reg_docs = (
            self.client.collection("tournament_registrations")
            .where("tournamentId", "==", tournament_id)
            .stream()
        )
        for reg_doc in reg_docs:
            reg_doc.reference.delete()
        ref.delete()
        return True

    def _serialize_registration(self, doc_id: str, d: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "id": doc_id,
            "tournamentId": d.get("tournamentId", ""),
            "tournamentTitle": d.get("tournamentTitle", ""),
            "game": d.get("game", ""),
            "uid": d.get("uid", ""),
            "userName": d.get("userName", ""),
            "userEmail": d.get("userEmail", ""),
            "teamName": d.get("teamName", ""),
            "captainIgn": d.get("captainIgn", ""),
            "inGameId": d.get("inGameId", ""),
            "squadPlayers": d.get("squadPlayers", ""),
            "contact": d.get("contact", ""),
            "paymentRef": d.get("paymentRef", ""),
            "paymentStatus": d.get("paymentStatus", "Pending"),
            "razorpayOrderId": d.get("razorpayOrderId", ""),
            "razorpayPaymentId": d.get("razorpayPaymentId", ""),
            "amountPaise": int(d.get("amountPaise", 0) or 0),
            "status": d.get("status", "Pending"),
            "createdAt": d.get("createdAt", 0),
        }

    def get_user_registration(self, tournament_id: str, uid: str) -> Optional[Dict[str, Any]]:
        doc_id = f"{tournament_id}_{uid}"
        snap = self.client.collection("tournament_registrations").document(doc_id).get()
        if not snap.exists:
            return None
        return self._serialize_registration(snap.id, snap.to_dict() or {})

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
        now = int(time.time() * 1000)
        doc_id = f"{tournament_id}_{uid}"
        amt = max(0, int(amount_paise or 0))
        payload = {
            "tournamentId": str(tournament_id),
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
            "createdAt": now,
        }
        self.client.collection("tournament_registrations").document(doc_id).set(payload)
        return {"id": doc_id, **payload}

    def list_user_registrations(self, uid: str) -> List[Dict[str, Any]]:
        docs = self.client.collection("tournament_registrations").where("uid", "==", uid).stream()
        items = [self._serialize_registration(doc.id, doc.to_dict() or {}) for doc in docs]
        items.sort(key=lambda x: x.get("createdAt", 0), reverse=True)
        return items

    def list_registrations(
        self, tournament_id: Optional[str] = None, limit: int = 200
    ) -> List[Dict[str, Any]]:
        if tournament_id:
            docs = (
                self.client.collection("tournament_registrations")
                .where("tournamentId", "==", tournament_id)
                .stream()
            )
            items = [self._serialize_registration(doc.id, doc.to_dict() or {}) for doc in docs]
            items.sort(key=lambda x: x.get("createdAt", 0), reverse=True)
            return items[:limit]
        docs = (
            self.client.collection("tournament_registrations")
            .order_by("createdAt", direction=firestore.Query.DESCENDING)
            .limit(limit)
            .stream()
        )
        return [self._serialize_registration(doc.id, doc.to_dict() or {}) for doc in docs]

    def update_registration_status(self, reg_id: str, status_label: str) -> bool:
        ref = self.client.collection("tournament_registrations").document(reg_id)
        if not ref.get().exists:
            return False
        ref.update({"status": status_label})
        return True

    def delete_registration(self, reg_id: str) -> bool:
        ref = self.client.collection("tournament_registrations").document(reg_id)
        if not ref.get().exists:
            return False
        ref.delete()
        return True

    def list_blog_posts(self) -> List[Dict[str, Any]]:
        docs = (
            self.client.collection("blog_posts")
            .order_by("createdAt", direction=firestore.Query.DESCENDING)
            .stream()
        )
        items: List[Dict[str, Any]] = []
        for doc in docs:
            d = doc.to_dict() or {}
            items.append(
                {
                    "id": doc.id,
                    "title": d.get("title", ""),
                    "category": d.get("category", "Community"),
                    "summary": d.get("summary", ""),
                    "imageUrl": d.get("imageUrl", ""),
                    "createdAt": d.get("createdAt", 0),
                }
            )
        return items

    def create_blog_post(
        self, title: str, category: str, summary: str, image_url: str = ""
    ) -> Dict[str, Any]:
        now = int(time.time() * 1000)
        payload = {
            "title": title,
            "category": category,
            "summary": summary,
            "imageUrl": image_url,
            "createdAt": now,
        }
        _, doc_ref = self.client.collection("blog_posts").add(payload)
        return {"id": doc_ref.id, **payload}

    def delete_blog_post(self, post_id: str) -> bool:
        ref = self.client.collection("blog_posts").document(post_id)
        if not ref.get().exists:
            return False
        ref.delete()
        return True

    def list_team_members(self) -> List[Dict[str, Any]]:
        docs = (
            self.client.collection("team_members")
            .order_by("createdAt", direction=firestore.Query.ASCENDING)
            .stream()
        )
        items: List[Dict[str, Any]] = []
        for doc in docs:
            d = doc.to_dict() or {}
            items.append(
                {
                    "id": doc.id,
                    "name": d.get("name", ""),
                    "role": d.get("role", ""),
                    "division": d.get("division", ""),
                    "bio": d.get("bio", ""),
                    "icon": d.get("icon", "fas fa-gamepad"),
                    "createdAt": d.get("createdAt", 0),
                }
            )
        return items

    def create_team_member(
        self,
        name: str,
        role: str,
        division: str = "",
        bio: str = "",
        icon: str = "fas fa-gamepad",
    ) -> Dict[str, Any]:
        now = int(time.time() * 1000)
        payload = {
            "name": name,
            "role": role,
            "division": division,
            "bio": bio,
            "icon": icon,
            "createdAt": now,
        }
        _, doc_ref = self.client.collection("team_members").add(payload)
        return {"id": doc_ref.id, **payload}

    def delete_team_member(self, member_id: str) -> bool:
        ref = self.client.collection("team_members").document(member_id)
        if not ref.get().exists:
            return False
        ref.delete()
        return True

    def get_stats(self) -> Dict[str, int]:
        members = self.list_members(limit=1000)
        banned_count = sum(1 for m in members if m.get("isBanned"))
        messages_count = len(list(self.client.collection("chat_messages").select([]).stream()))
        tournaments_count = len(list(self.client.collection("tournaments").select([]).stream()))
        registrations_count = len(list(self.client.collection("tournament_registrations").select([]).stream()))
        blog_count = len(list(self.client.collection("blog_posts").select([]).stream()))
        team_count = len(list(self.client.collection("team_members").select([]).stream()))
        return {
            "membersCount": len(members),
            "bannedCount": banned_count,
            "messagesCount": messages_count,
            "tournamentsCount": tournaments_count,
            "registrationsCount": registrations_count,
            "blogCount": blog_count,
            "teamCount": team_count,
        }
