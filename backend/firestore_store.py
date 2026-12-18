import time
from typing import Any, Dict, List, Optional, Tuple

import firebase_admin
from firebase_admin import firestore

from .db import (
    DEFAULT_SITE_SETTINGS,
    DEFAULT_TEAM_MEMBERS,
    SLOT_HOLD_TTL_MS,
    DuplicateRegistrationError,
    SlotFullError,
    TournamentClosedError,
    TournamentNotFoundError,
)


class FirestoreStore:
    backend_name = "firestore"

    def __init__(self, fb_app: firebase_admin.App) -> None:
        self.client = firestore.client(app=fb_app)

    def init(self) -> None:
        # Verify Firestore connection & seed initial site settings + team cards if missing
        settings_ref = self.client.collection("site_settings").document("public")
        snap = settings_ref.get(retry=None, timeout=8.0)
        if not snap.exists:
            settings_ref.set(dict(DEFAULT_SITE_SETTINGS))

        team_col = self.client.collection("team_members")
        if not snap.exists:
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
                            "photoUrl": "",
                            "linkUrl": "",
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

    def _counts_by_tournament(self) -> Tuple[Dict[str, int], Dict[str, int]]:
        reg_counts: Dict[str, int] = {}
        registered_keys = set()
        for doc in self.client.collection("tournament_registrations").stream():
            d = doc.to_dict() or {}
            tid = str(d.get("tournamentId", ""))
            uid = str(d.get("uid", ""))
            if tid and uid:
                registered_keys.add((tid, uid))
            if d.get("status", "Pending") == "Rejected":
                continue
            if tid:
                reg_counts[tid] = reg_counts.get(tid, 0) + 1

        now = int(time.time() * 1000)
        hold_counts: Dict[str, int] = {}
        for doc in self.client.collection("tournament_holds").stream():
            d = doc.to_dict() or {}
            tid = str(d.get("tournamentId", ""))
            uid = str(d.get("uid", ""))
            if int(d.get("expiresAt", 0) or 0) <= now:
                continue
            if (tid, uid) in registered_keys:
                continue
            if tid:
                hold_counts[tid] = hold_counts.get(tid, 0) + 1
        return reg_counts, hold_counts

    def list_tournaments(self) -> List[Dict[str, Any]]:
        reg_counts, hold_counts = self._counts_by_tournament()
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
                    "registrationCount": reg_counts.get(doc.id, 0),
                    "reservedCount": hold_counts.get(doc.id, 0),
                    "hasRoomCredentials": bool(d.get("roomIdEnc") and d.get("roomPasswordEnc")),
                    "roomReleaseAt": int(d.get("roomReleaseAt", 0) or 0),
                    "roomReleasedAt": int(d.get("roomReleasedAt", 0) or 0),
                    "createdAt": d.get("createdAt", 0),
                }
            )
        return items

    def get_tournament(self, tournament_id: str) -> Optional[Dict[str, Any]]:
        snap = self.client.collection("tournaments").document(tournament_id).get()
        if not snap.exists:
            return None
        d = snap.to_dict() or {}
        reg_docs = list(
            self.client.collection("tournament_registrations")
            .where("tournamentId", "==", tournament_id)
            .stream()
        )
        registered_uids = set()
        reg_count = 0
        for r in reg_docs:
            rd = r.to_dict() or {}
            if rd.get("uid"):
                registered_uids.add(str(rd["uid"]))
            if rd.get("status", "Pending") != "Rejected":
                reg_count += 1

        now = int(time.time() * 1000)
        hold_docs = (
            self.client.collection("tournament_holds")
            .where("tournamentId", "==", tournament_id)
            .stream()
        )
        hold_count = sum(
            1
            for h in hold_docs
            if int((h.to_dict() or {}).get("expiresAt", 0) or 0) > now
            and str((h.to_dict() or {}).get("uid", "")) not in registered_uids
        )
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
            "reservedCount": hold_count,
            "hasRoomCredentials": bool(d.get("roomIdEnc") and d.get("roomPasswordEnc")),
            "roomReleaseAt": int(d.get("roomReleaseAt", 0) or 0),
            "roomReleasedAt": int(d.get("roomReleasedAt", 0) or 0),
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
            "roomIdEnc": "",
            "roomPasswordEnc": "",
            "roomReleaseAt": 0,
            "roomUpdatedAt": 0,
            "roomReleasedAt": 0,
            "createdAt": now,
        }
        _, doc_ref = self.client.collection("tournaments").add(payload)
        public_payload = {k: v for k, v in payload.items() if k not in ("roomIdEnc", "roomPasswordEnc", "roomUpdatedAt")}
        return {
            "id": doc_ref.id,
            **public_payload,
            "hasRoomCredentials": False,
            "registrationCount": 0,
            "reservedCount": 0,
        }

    def set_tournament_room_credentials(
        self,
        tournament_id: str,
        room_id_enc: str,
        room_password_enc: str,
        release_at_ms: int,
        reset_notifications: bool = True,
    ) -> Optional[Dict[str, Any]]:
        ref = self.client.collection("tournaments").document(tournament_id)
        if not ref.get().exists:
            return None
        now = int(time.time() * 1000)
        updates: Dict[str, Any] = {
            "roomIdEnc": room_id_enc,
            "roomPasswordEnc": room_password_enc,
            "roomReleaseAt": max(0, int(release_at_ms or 0)),
            "roomUpdatedAt": now,
        }
        if reset_notifications:
            updates["roomReleasedAt"] = 0
        ref.update(updates)
        if reset_notifications:
            reg_docs = (
                self.client.collection("tournament_registrations")
                .where("tournamentId", "==", tournament_id)
                .stream()
            )
            for reg_doc in reg_docs:
                reg_doc.reference.update({"roomNotifiedAt": 0, "roomNotifyError": ""})
        return self.get_tournament_room_secret(tournament_id)

    def _serialize_room_secret(self, doc_id: str, d: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "id": doc_id,
            "title": d.get("title", ""),
            "game": d.get("game", ""),
            "schedule": d.get("schedule", ""),
            "status": d.get("status", "Upcoming"),
            "roomIdEnc": d.get("roomIdEnc", ""),
            "roomPasswordEnc": d.get("roomPasswordEnc", ""),
            "roomReleaseAt": int(d.get("roomReleaseAt", 0) or 0),
            "roomUpdatedAt": int(d.get("roomUpdatedAt", 0) or 0),
            "roomReleasedAt": int(d.get("roomReleasedAt", 0) or 0),
        }

    def get_tournament_room_secret(self, tournament_id: str) -> Optional[Dict[str, Any]]:
        snap = self.client.collection("tournaments").document(tournament_id).get()
        if not snap.exists:
            return None
        return self._serialize_room_secret(snap.id, snap.to_dict() or {})

    def list_tournament_room_secrets(self) -> Dict[str, Dict[str, Any]]:
        docs = self.client.collection("tournaments").stream()
        return {doc.id: self._serialize_room_secret(doc.id, doc.to_dict() or {}) for doc in docs}

    def list_tournaments_due_for_room_release(self, now_ms: int) -> List[Dict[str, Any]]:
        due: List[Dict[str, Any]] = []
        for secret in self.list_tournament_room_secrets().values():
            rel_at = int(secret.get("roomReleaseAt", 0) or 0)
            if secret.get("roomIdEnc") and secret.get("roomPasswordEnc") and 0 < rel_at <= now_ms:
                due.append(secret)
        return due

    def mark_tournament_room_released(self, tournament_id: str, released_at_ms: int) -> None:
        ref = self.client.collection("tournaments").document(tournament_id)
        snap = ref.get()
        if not snap.exists:
            return
        d = snap.to_dict() or {}
        if int(d.get("roomReleasedAt", 0) or 0) == 0:
            ref.update({"roomReleasedAt": int(released_at_ms)})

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
        hold_docs = (
            self.client.collection("tournament_holds")
            .where("tournamentId", "==", tournament_id)
            .stream()
        )
        for hold_doc in hold_docs:
            hold_doc.reference.delete()
        self.client.collection("tournament_overlays").document(str(tournament_id)).delete()
        ref.delete()
        return True

    def reserve_slot_hold(
        self, tournament_id: str, uid: str, ttl_ms: int = SLOT_HOLD_TTL_MS
    ) -> Dict[str, Any]:
        now = int(time.time() * 1000)
        expires_at = now + max(1000, int(ttl_ms))
        t_ref = self.client.collection("tournaments").document(tournament_id)
        reg_ref = self.client.collection("tournament_registrations").document(f"{tournament_id}_{uid}")
        hold_ref = self.client.collection("tournament_holds").document(f"{tournament_id}_{uid}")
        txn = self.client.transaction()

        @firestore.transactional
        def _txn_hold(transaction):
            t_snap = t_ref.get(transaction=transaction)
            if not t_snap.exists:
                raise TournamentNotFoundError("Tournament not found.")
            t_data = t_snap.to_dict() or {}
            if (t_data.get("status") or "").strip().lower() != "open":
                raise TournamentClosedError(
                    f"Registration is closed (current status: {t_data.get('status', 'Upcoming')})."
                )
            if reg_ref.get(transaction=transaction).exists:
                raise DuplicateRegistrationError("You have already registered for this tournament.")

            hold_docs = list(
                self.client.collection("tournament_holds")
                .where("tournamentId", "==", str(tournament_id))
                .stream(transaction=transaction)
            )
            max_slots = int(t_data.get("maxSlots", 0) or 0)
            expired_refs = []
            other_holds = 0
            for h_doc in hold_docs:
                hd = h_doc.to_dict() or {}
                if int(hd.get("expiresAt", 0) or 0) <= now:
                    expired_refs.append(h_doc.reference)
                elif str(hd.get("uid", "")) != uid:
                    other_holds += 1

            if max_slots > 0:
                reg_docs = list(
                    self.client.collection("tournament_registrations")
                    .where("tournamentId", "==", str(tournament_id))
                    .stream(transaction=transaction)
                )
                active_regs = sum(
                    1 for r in reg_docs if (r.to_dict() or {}).get("status", "Pending") != "Rejected"
                )
                if (active_regs + other_holds) >= max_slots:
                    raise SlotFullError(
                        "All slots are currently booked or reserved by players completing payment."
                    )

            for exp_ref in expired_refs:
                transaction.delete(exp_ref)
            transaction.set(
                hold_ref,
                {
                    "tournamentId": str(tournament_id),
                    "uid": uid,
                    "expiresAt": expires_at,
                    "createdAt": now,
                },
            )

        _txn_hold(txn)
        return {"tournamentId": str(tournament_id), "uid": uid, "expiresAt": expires_at}

    def release_slot_hold(self, tournament_id: str, uid: str) -> None:
        self.client.collection("tournament_holds").document(f"{tournament_id}_{uid}").delete()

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
            "roomNotifiedAt": int(d.get("roomNotifiedAt", 0) or 0),
            "roomNotifyError": d.get("roomNotifyError", ""),
            "createdAt": d.get("createdAt", 0),
        }

    def get_registration_by_id(self, reg_id: str) -> Optional[Dict[str, Any]]:
        snap = self.client.collection("tournament_registrations").document(reg_id).get()
        if not snap.exists:
            return None
        return self._serialize_registration(snap.id, snap.to_dict() or {})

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
            "roomNotifiedAt": 0,
            "roomNotifyError": "",
            "createdAt": now,
        }
        t_ref = self.client.collection("tournaments").document(tournament_id)
        reg_ref = self.client.collection("tournament_registrations").document(doc_id)
        hold_ref = self.client.collection("tournament_holds").document(doc_id)
        txn = self.client.transaction()

        @firestore.transactional
        def _txn_register(transaction):
            t_snap = t_ref.get(transaction=transaction)
            if not t_snap.exists:
                raise TournamentNotFoundError("Tournament not found.")
            t_data = t_snap.to_dict() or {}
            if (t_data.get("status") or "").strip().lower() != "open":
                raise TournamentClosedError(
                    f"Registration is closed (current status: {t_data.get('status', 'Upcoming')})."
                )
            if reg_ref.get(transaction=transaction).exists:
                raise DuplicateRegistrationError("You have already registered for this tournament.")

            hold_docs = list(
                self.client.collection("tournament_holds")
                .where("tournamentId", "==", str(tournament_id))
                .stream(transaction=transaction)
            )
            expired_refs = []
            other_holds = 0
            own_hold_exists = False
            for h_doc in hold_docs:
                hd = h_doc.to_dict() or {}
                if str(hd.get("uid", "")) == uid:
                    own_hold_exists = True
                elif int(hd.get("expiresAt", 0) or 0) <= now:
                    expired_refs.append(h_doc.reference)
                else:
                    other_holds += 1

            max_slots = int(t_data.get("maxSlots", 0) or 0)
            if max_slots > 0:
                reg_docs = list(
                    self.client.collection("tournament_registrations")
                    .where("tournamentId", "==", str(tournament_id))
                    .stream(transaction=transaction)
                )
                active_regs = sum(
                    1 for r in reg_docs if (r.to_dict() or {}).get("status", "Pending") != "Rejected"
                )
                if (active_regs + other_holds) >= max_slots:
                    raise SlotFullError("This tournament is full. All slots have been claimed.")

            for exp_ref in expired_refs:
                transaction.delete(exp_ref)
            if own_hold_exists:
                transaction.delete(hold_ref)
            transaction.set(reg_ref, payload)

        _txn_register(txn)
        return {"id": doc_id, **payload}

    def list_registrations_for_room_dispatch(
        self, tournament_id: str, only_unnotified: bool = True
    ) -> List[Dict[str, Any]]:
        docs = (
            self.client.collection("tournament_registrations")
            .where("tournamentId", "==", str(tournament_id))
            .stream()
        )
        items: List[Dict[str, Any]] = []
        for doc in docs:
            item = self._serialize_registration(doc.id, doc.to_dict() or {})
            if item.get("status") != "Approved":
                continue
            if only_unnotified and int(item.get("roomNotifiedAt", 0) or 0) > 0:
                continue
            items.append(item)
        items.sort(key=lambda x: x.get("createdAt", 0))
        return items

    def mark_registration_room_notification(
        self, reg_id: str, notified_at_ms: int, error: str = ""
    ) -> None:
        ref = self.client.collection("tournament_registrations").document(reg_id)
        if not ref.get().exists:
            return
        ref.update(
            {
                "roomNotifiedAt": max(0, int(notified_at_ms or 0)),
                "roomNotifyError": (error or "")[:240],
            }
        )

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
                    "photoUrl": d.get("photoUrl", ""),
                    "linkUrl": d.get("linkUrl", ""),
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
        photo_url: str = "",
        link_url: str = "",
    ) -> Dict[str, Any]:
        now = int(time.time() * 1000)
        payload = {
            "name": name,
            "role": role,
            "division": division,
            "bio": bio,
            "icon": icon,
            "photoUrl": photo_url,
            "linkUrl": link_url,
            "createdAt": now,
        }
        _, doc_ref = self.client.collection("team_members").add(payload)
        return {"id": doc_ref.id, **payload}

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
        ref = self.client.collection("team_members").document(member_id)
        snap = ref.get()
        if not snap.exists:
            return None
        existing = snap.to_dict() or {}
        updates = {
            "name": name,
            "role": role,
            "division": division,
            "bio": bio,
            "icon": icon,
            "photoUrl": photo_url,
            "linkUrl": link_url,
        }
        ref.update(updates)
        return {
            "id": member_id,
            **updates,
            "createdAt": existing.get("createdAt", 0),
        }

    def delete_team_member(self, member_id: str) -> bool:
        ref = self.client.collection("team_members").document(member_id)
        if not ref.get().exists:
            return False
        ref.delete()
        return True

    def get_overlay_state(self, overlay_key: str) -> Dict[str, Any]:
        key = str(overlay_key or "default").strip() or "default"
        snap = self.client.collection("tournament_overlays").document(key).get()
        if snap.exists:
            data = snap.to_dict() or {}
            if isinstance(data, dict):
                return data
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
        self.client.collection("tournament_overlays").document(key).set(payload)
        return payload

    def subscribe_newsletter(self, email: str, source: str = "") -> Dict[str, Any]:
        clean_email = email.strip().lower()[:120]
        doc_id = clean_email.replace("/", "_")
        ref = self.client.collection("newsletter_subscribers").document(doc_id)
        snap = ref.get()
        if snap.exists:
            d = snap.to_dict() or {}
            return {
                "id": snap.id,
                "email": str(d.get("email") or clean_email),
                "source": str(d.get("source") or ""),
                "createdAt": int(d.get("createdAt", 0) or 0),
            }
        now = int(time.time() * 1000)
        payload = {"email": clean_email, "source": source.strip()[:60], "createdAt": now}
        ref.set(payload)
        return {"id": doc_id, **payload}

    def list_newsletter_subscribers(self, limit: int = 200) -> List[Dict[str, Any]]:
        docs = (
            self.client.collection("newsletter_subscribers")
            .order_by("createdAt", direction=firestore.Query.DESCENDING)
            .limit(limit)
            .stream()
        )
        return [
            {
                "id": doc.id,
                "email": str((doc.to_dict() or {}).get("email", "")),
                "source": str((doc.to_dict() or {}).get("source", "")),
                "createdAt": int((doc.to_dict() or {}).get("createdAt", 0) or 0),
            }
            for doc in docs
        ]

    def delete_newsletter_subscriber(self, sub_id: str) -> bool:
        ref = self.client.collection("newsletter_subscribers").document(sub_id)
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
