"""Auto-mail script to email all Approved UEC tournament squads.

Usage (from repo root):
  backend\\.venv\\Scripts\\python.exe backend\\send_approval_mails.py --dry-run
  backend\\.venv\\Scripts\\python.exe backend\\send_approval_mails.py
  backend\\.venv\\Scripts\\python.exe backend\\send_approval_mails.py --tournament-id 1
  backend\\.venv\\Scripts\\python.exe backend\\send_approval_mails.py --watch 30
"""

import argparse
import sys
import time
from pathlib import Path
from typing import Any, Callable, Dict, Optional

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.config import Settings, settings as default_settings  # noqa: E402
from backend.mail_service import (  # noqa: E402
    DEFAULT_ROOM_SENT_LOG_PATH,
    DEFAULT_SENT_LOG_PATH,
    is_valid_email,
    load_sent_log,
    mark_sent_in_log,
    room_mail_key,
    save_sent_log,
    send_approval_email_sync,
    send_room_credentials_email_sync,
)
from backend.main import StoreType, create_store  # noqa: E402
from backend.room_service import decrypt_room_secret  # noqa: E402


def process_approved_mails(
    store: StoreType,
    cfg: Settings,
    *,
    tournament_id: Optional[str] = None,
    dry_run: bool = False,
    resend: bool = False,
    limit: int = 0,
    state_file: Path = DEFAULT_SENT_LOG_PATH,
    sender_fn: Optional[Callable[[Dict[str, Any], Optional[Dict[str, Any]], Settings], Dict[str, Any]]] = None,
) -> Dict[str, int]:
    """Find Approved registrations and email squads that have not been notified yet."""
    tournaments = {str(t.get("id")): t for t in store.list_tournaments()}
    registrations = store.list_registrations(tournament_id=tournament_id or None, limit=2000)
    approved = [r for r in registrations if str(r.get("status") or "") == "Approved"]

    sent_log = {} if resend else load_sent_log(state_file)
    send_fn = sender_fn or send_approval_email_sync

    summary = {
        "approved_total": len(approved),
        "sent": 0,
        "would_send": 0,
        "skipped_already_sent": 0,
        "skipped_no_email": 0,
        "failed": 0,
    }

    processed = 0
    for reg in approved:
        reg_id = str(reg.get("id") or "")
        to_email = str(reg.get("userEmail") or "").strip()
        team_name = str(reg.get("teamName") or "Squad")
        tid = str(reg.get("tournamentId") or "")
        tournament = tournaments.get(tid)

        if not is_valid_email(to_email):
            summary["skipped_no_email"] += 1
            continue

        if not resend and reg_id in sent_log:
            summary["skipped_already_sent"] += 1
            continue

        if limit > 0 and processed >= limit:
            break
        processed += 1

        if dry_run:
            summary["would_send"] += 1
            print(f"[DRY-RUN] Would email {to_email} | Team: {team_name} | Tournament: {(tournament or {}).get('title') or reg.get('tournamentTitle')}")
            continue

        res = send_fn(reg, tournament, cfg)
        if res.get("ok"):
            summary["sent"] += 1
            sent_log = mark_sent_in_log(reg, path=state_file, sent_map=sent_log)
            print(f"[SENT] {to_email} | Team: {team_name}")
        else:
            summary["failed"] += 1
            print(f"[FAILED] {to_email} | Team: {team_name} | Reason: {res.get('error') or res.get('reason')}")

    return summary


def process_room_mails(
    store: StoreType,
    cfg: Settings,
    *,
    tournament_id: Optional[str] = None,
    dry_run: bool = False,
    resend: bool = False,
    limit: int = 0,
    state_file: Path = DEFAULT_ROOM_SENT_LOG_PATH,
    sender_fn: Optional[Callable[[Dict[str, Any], Optional[Dict[str, Any]], str, str, Settings], Dict[str, Any]]] = None,
) -> Dict[str, int]:
    """Email decrypted Room ID & Password to Approved squads for released tournaments."""
    secrets = store.list_tournament_room_secrets()
    sent_log = {} if resend else load_sent_log(state_file)
    send_fn = sender_fn or send_room_credentials_email_sync
    now_ms = int(time.time() * 1000)

    summary = {
        "approved_total": 0,
        "sent": 0,
        "would_send": 0,
        "skipped_already_sent": 0,
        "skipped_no_email": 0,
        "failed": 0,
    }

    processed = 0
    for tid, sec in secrets.items():
        if tournament_id and str(tid) != str(tournament_id):
            continue
        rel_at = int(sec.get("roomReleaseAt", 0) or 0)
        if not (sec.get("roomIdEnc") and sec.get("roomPasswordEnc") and 0 < rel_at <= now_ms):
            continue
        room_id = decrypt_room_secret(sec["roomIdEnc"], cfg)
        room_pw = decrypt_room_secret(sec["roomPasswordEnc"], cfg)
        if not (room_id and room_pw):
            continue

        regs = store.list_registrations_for_room_dispatch(tid, only_unnotified=False)
        for reg in regs:
            summary["approved_total"] += 1
            reg_id = str(reg.get("id") or "")
            to_email = str(reg.get("userEmail") or "").strip()
            team_name = str(reg.get("teamName") or "Squad")
            if not is_valid_email(to_email):
                summary["skipped_no_email"] += 1
                continue
            key = room_mail_key(reg_id, room_id, room_pw)
            if not resend and key in sent_log:
                summary["skipped_already_sent"] += 1
                continue
            if limit > 0 and processed >= limit:
                return summary
            processed += 1

            if dry_run:
                summary["would_send"] += 1
                print(f"[DRY-RUN][ROOM] Would email {to_email} | Team: {team_name} | Room: {room_id}")
                continue

            res = send_fn(reg, sec, room_id, room_pw, cfg)
            if res.get("ok"):
                summary["sent"] += 1
                sent_log[key] = {
                    "registrationId": reg_id,
                    "email": to_email,
                    "teamName": team_name,
                    "tournamentId": str(tid),
                    "sentAt": int(time.time() * 1000),
                }
                save_sent_log(sent_log, state_file)
                print(f"[SENT][ROOM] {to_email} | Team: {team_name} | Room: {room_id}")
            else:
                summary["failed"] += 1
                print(f"[FAILED][ROOM] {to_email} | Team: {team_name} | Reason: {res.get('error') or res.get('reason')}")
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Send approval or room credential emails to Approved UEC squads.")
    parser.add_argument("--tournament-id", default="", help="Only email approved teams for this tournament ID.")
    parser.add_argument("--room-mails", action="store_true", help="Send released Room ID & Password emails instead of slot approval emails.")
    parser.add_argument("--dry-run", action="store_true", help="Preview recipients without sending emails.")
    parser.add_argument("--resend", action="store_true", help="Re-send even if already recorded in sent log.")
    parser.add_argument("--limit", type=int, default=0, help="Maximum number of emails to send in one pass (0 = no limit).")
    parser.add_argument("--watch", type=int, default=0, help="Poll every N seconds and auto-mail newly approved teams.")
    parser.add_argument("--state-file", default="", help="Path to JSON log tracking sent registration IDs.")
    args = parser.parse_args()

    cfg = default_settings
    if not args.dry_run and not cfg.mail_enabled:
        print(
            "Mail transport not configured. Set UEC_MAIL_WEBHOOK_URL (or UEC_SMTP_USER + UEC_SMTP_PASSWORD) "
            "in backend/.env, or pass --dry-run to preview recipients.",
            file=sys.stderr,
        )
        return 1

    store = create_store(cfg)
    default_log = DEFAULT_ROOM_SENT_LOG_PATH if args.room_mails else DEFAULT_SENT_LOG_PATH
    state_path = Path(args.state_file) if args.state_file else default_log
    tid = args.tournament_id.strip() or None

    def _run_once() -> Dict[str, int]:
        if args.room_mails:
            summary = process_room_mails(
                store,
                cfg,
                tournament_id=tid,
                dry_run=args.dry_run,
                resend=args.resend,
                limit=max(0, args.limit),
                state_file=state_path,
            )
        else:
            summary = process_approved_mails(
                store,
                cfg,
                tournament_id=tid,
                dry_run=args.dry_run,
                resend=args.resend,
                limit=max(0, args.limit),
                state_file=state_path,
            )
        print(
            f"Summary ({store.backend_name}): approved={summary['approved_total']}, "
            f"sent={summary['sent']}, would_send={summary['would_send']}, "
            f"already_sent={summary['skipped_already_sent']}, no_email={summary['skipped_no_email']}, "
            f"failed={summary['failed']}"
        )
        return summary

    if args.watch and args.watch > 0:
        print(f"Watching for newly Approved teams every {args.watch}s (Ctrl+C to stop)...")
        try:
            while True:
                _run_once()
                time.sleep(args.watch)
        except KeyboardInterrupt:
            print("\nStopped.")
            return 0

    res = _run_once()
    return 1 if res["failed"] > 0 else 0


if __name__ == "__main__":
    raise SystemExit(main())
