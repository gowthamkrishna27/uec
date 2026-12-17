import datetime
import io
import json
import re
import time
import urllib.parse
import zipfile
from typing import Any, Dict, List, Optional, Tuple
from xml.sax.saxutils import escape as xml_escape

import anyio
import httpx
from google.auth.transport.requests import Request as GoogleAuthRequest
from google.oauth2 import service_account

from .config import Settings

SHEETS_SCOPE = "https://www.googleapis.com/auth/spreadsheets"
SHEETS_API_BASE = "https://sheets.googleapis.com/v4/spreadsheets"
IST_TZ = datetime.timezone(datetime.timedelta(hours=5, minutes=30))

APPROVED_SHEET_HEADERS: List[str] = [
    "S.No",
    "Name",
    "Phone",
    "Email",
    "Team Name",
    "Captain IGN",
    "In-Game UID",
    "Squad Roster",
    "Tournament",
    "Game",
    "Schedule",
    "Prize Pool",
    "Entry Fee",
    "Amount Paid (INR)",
    "Payment Status",
    "Payment Ref",
    "Razorpay Order ID",
    "Razorpay Payment ID",
    "Approval Status",
    "Room WhatsApp Notified",
    "Account UID",
    "Registration ID",
    "Registered At (IST)",
]


def extract_google_sheet_id(raw: str) -> str:
    text = (raw or "").strip()
    if not text:
        return ""
    match = re.search(r"/spreadsheets/d/([a-zA-Z0-9-_]+)", text)
    if match:
        return match.group(1)
    if re.fullmatch(r"[a-zA-Z0-9-_]{20,120}", text):
        return text
    return ""


def normalize_google_sheet_url(raw: str) -> str:
    sheet_id = extract_google_sheet_id(raw)
    if not sheet_id:
        return ""
    return f"https://docs.google.com/spreadsheets/d/{sheet_id}/edit"


def _load_service_account_info(cfg: Settings) -> Optional[Dict[str, Any]]:
    raw_json = (cfg.firebase_service_account_json or "").strip()
    if raw_json:
        try:
            data = json.loads(raw_json)
            if isinstance(data, dict):
                return data
        except Exception:
            return None
    if cfg.firebase_service_account_path.is_file():
        try:
            data = json.loads(cfg.firebase_service_account_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            return None
    return None


def get_service_account_email(cfg: Settings) -> str:
    info = _load_service_account_info(cfg)
    if not info:
        return ""
    return str(info.get("client_email") or "").strip()


def _fetch_sheets_access_token_sync(cfg: Settings) -> str:
    info = _load_service_account_info(cfg)
    if not info:
        raise RuntimeError(
            "Google Service Account credentials not configured on backend."
        )
    creds = service_account.Credentials.from_service_account_info(
        info, scopes=[SHEETS_SCOPE]
    )
    creds.refresh(GoogleAuthRequest())
    if not creds.token:
        raise RuntimeError("Could not obtain Google OAuth access token for Sheets API.")
    return str(creds.token)


async def get_sheets_access_token(cfg: Settings) -> str:
    return await anyio.to_thread.run_sync(_fetch_sheets_access_token_sync, cfg)


def _format_ist_timestamp(ms_val: Any) -> str:
    try:
        ms = int(ms_val or 0)
    except (TypeError, ValueError):
        return ""
    if ms <= 0:
        return ""
    dt = datetime.datetime.fromtimestamp(ms / 1000.0, tz=IST_TZ)
    return dt.strftime("%Y-%m-%d %H:%M IST")


def _sanitize_tab_title(raw_title: str, fallback: str = "Tournament", max_len: int = 90) -> str:
    cleaned = re.sub(r"[\[\]\*\?\/\\:]", " ", str(raw_title or ""))
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if not cleaned:
        cleaned = fallback
    return cleaned[:max_len].strip()


def build_tournament_tab_titles(tournaments: List[Dict[str, Any]]) -> Dict[str, str]:
    """Return a unique Google Sheet tab title per tournament id."""
    raw_by_id: Dict[str, str] = {}
    counts: Dict[str, int] = {}
    for t in tournaments:
        tid = str(t.get("id", "")).strip()
        if not tid:
            continue
        base = _sanitize_tab_title(t.get("title") or f"Tournament {tid}", fallback=f"Tournament {tid}", max_len=82)
        key = base.lower()
        counts[key] = counts.get(key, 0) + 1
        raw_by_id[tid] = base

    resolved: Dict[str, str] = {}
    used_lower: set[str] = set()
    for t in tournaments:
        tid = str(t.get("id", "")).strip()
        if not tid:
            continue
        base = raw_by_id[tid]
        candidate = base
        if counts.get(base.lower(), 0) > 1 or candidate.lower() in used_lower:
            suffix = f" ({tid[-6:]})"
            candidate = f"{base[: max(1, 90 - len(suffix))]}{suffix}"
        while candidate.lower() in used_lower:
            candidate = f"{candidate[:85]}_{tid[-3:]}"
        used_lower.add(candidate.lower())
        resolved[tid] = candidate
    return resolved


def _sort_key_reg(reg: Dict[str, Any]) -> Tuple[int, str]:
    try:
        created = int(reg.get("createdAt") or 0)
    except (TypeError, ValueError):
        created = 0
    rid = str(reg.get("id") or "")
    return (created, rid.zfill(12) if rid.isdigit() else rid)


def build_approved_rows_for_tournament(
    tournament: Dict[str, Any], registrations: List[Dict[str, Any]]
) -> List[List[Any]]:
    tid = str(tournament.get("id", ""))
    approved = [
        r
        for r in registrations
        if str(r.get("tournamentId", "")) == tid and str(r.get("status", "")) == "Approved"
    ]
    approved.sort(key=_sort_key_reg)

    rows: List[List[Any]] = []
    t_title = str(tournament.get("title") or "")
    t_game = str(tournament.get("game") or "")
    t_schedule = str(tournament.get("schedule") or "")
    t_prize = str(tournament.get("prize") or "")
    t_entry = str(tournament.get("entryFee") or "Free")

    for idx, reg in enumerate(approved, start=1):
        amount_paise = int(reg.get("amountPaise") or 0)
        amount_inr: Any = round(amount_paise / 100.0, 2) if amount_paise > 0 else 0
        notified_at = int(reg.get("roomNotifiedAt") or 0)
        room_notified_str = f"Yes ({_format_ist_timestamp(notified_at)})" if notified_at > 0 else "No"
        display_name = str(reg.get("userName") or "").strip() or str(reg.get("captainIgn") or "").strip()

        rows.append(
            [
                idx,
                display_name,
                str(reg.get("contact") or ""),
                str(reg.get("userEmail") or ""),
                str(reg.get("teamName") or ""),
                str(reg.get("captainIgn") or ""),
                str(reg.get("inGameId") or ""),
                str(reg.get("squadPlayers") or ""),
                str(reg.get("tournamentTitle") or t_title),
                str(reg.get("game") or t_game),
                t_schedule,
                t_prize,
                t_entry,
                amount_inr,
                str(reg.get("paymentStatus") or "Pending"),
                str(reg.get("paymentRef") or ""),
                str(reg.get("razorpayOrderId") or ""),
                str(reg.get("razorpayPaymentId") or ""),
                str(reg.get("status") or "Approved"),
                room_notified_str,
                str(reg.get("uid") or ""),
                str(reg.get("id") or ""),
                _format_ist_timestamp(reg.get("createdAt")),
            ]
        )
    return rows


def _col_index_to_letter(col_idx_1_based: int) -> str:
    letters = []
    n = col_idx_1_based
    while n > 0:
        n, rem = divmod(n - 1, 26)
        letters.append(chr(65 + rem))
    return "".join(reversed(letters))


def _format_google_api_error(resp: httpx.Response, service_email: str) -> str:
    detail = ""
    try:
        payload = resp.json()
        detail = str(payload.get("error", {}).get("message") or "")
    except Exception:
        detail = (resp.text or "")[:200]

    if resp.status_code == 403:
        if "has not been used in project" in detail or "disabled" in detail.lower():
            return "Enable Google Sheets API in Google Cloud Console for this project."
        if service_email:
            return f"Permission denied: Share your Google Sheet (Editor access) with {service_email}."
        return "Permission denied by Google Sheets API."
    if resp.status_code == 404:
        return "Google Sheet not found. Verify the Spreadsheet link."
    return detail or f"Google Sheets API error (HTTP {resp.status_code})."


async def _post_webhook_sync(
    webhook_url: str,
    tournament: Dict[str, Any],
    tab_title: str,
    sheet_id: str,
    rows: List[List[Any]],
) -> None:
    if not webhook_url:
        return
    payload = {
        "spreadsheetId": sheet_id,
        "tabTitle": tab_title,
        "tournamentId": str(tournament.get("id", "")),
        "tournamentTitle": str(tournament.get("title", "")),
        "game": str(tournament.get("game", "")),
        "headers": APPROVED_SHEET_HEADERS,
        "rows": rows,
        "approvedCount": len(rows),
        "syncedAt": int(time.time() * 1000),
    }
    async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:
        resp = await client.post(webhook_url, json=payload)
        if resp.status_code >= 400:
            raise RuntimeError(f"Webhook returned HTTP {resp.status_code}")


async def sync_tournament_to_google_sheet(
    cfg: Settings,
    site_settings: Dict[str, Any],
    tournament: Dict[str, Any],
    all_tournaments: List[Dict[str, Any]],
    registrations: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Sync Approved registrations for one tournament to its linked Google Sheet tab."""
    tid = str(tournament.get("id", ""))
    per_t_urls = site_settings.get("googleSheetTournamentUrls") or {}
    if not isinstance(per_t_urls, dict):
        per_t_urls = {}

    raw_target = str(per_t_urls.get(tid) or site_settings.get("googleSheetUrl") or cfg.google_sheet_id or "").strip()
    sheet_id = extract_google_sheet_id(raw_target)
    webhook_url = str(site_settings.get("googleSheetWebhookUrl") or cfg.google_sheet_webhook_url or "").strip()

    tab_titles = build_tournament_tab_titles(all_tournaments or [tournament])
    tab_title = tab_titles.get(tid) or _sanitize_tab_title(str(tournament.get("title") or f"Tournament {tid}"))
    rows = build_approved_rows_for_tournament(tournament, registrations)
    values = [APPROVED_SHEET_HEADERS] + rows

    if not sheet_id and not webhook_url:
        raise RuntimeError("No linked Google Sheet URL or Webhook URL configured.")

    sheet_gid: Optional[int] = None
    canonical_url = normalize_google_sheet_url(raw_target)

    if sheet_id:
        service_email = get_service_account_email(cfg)
        token = await get_sheets_access_token(cfg)
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }
        async with httpx.AsyncClient(timeout=20.0) as client:
            meta_resp = await client.get(
                f"{SHEETS_API_BASE}/{sheet_id}",
                params={"fields": "spreadsheetId,properties.title,sheets(properties(sheetId,title))"},
                headers=headers,
            )
            if meta_resp.status_code >= 400:
                raise RuntimeError(_format_google_api_error(meta_resp, service_email))

            meta = meta_resp.json()
            for sh in meta.get("sheets") or []:
                props = sh.get("properties") or {}
                if props.get("title") == tab_title:
                    sheet_gid = int(props.get("sheetId", 0))
                    break

            if sheet_gid is None:
                add_resp = await client.post(
                    f"{SHEETS_API_BASE}/{sheet_id}:batchUpdate",
                    headers=headers,
                    json={"requests": [{"addSheet": {"properties": {"title": tab_title}}}]},
                )
                if add_resp.status_code >= 400:
                    raise RuntimeError(_format_google_api_error(add_resp, service_email))
                replies = add_resp.json().get("replies") or []
                if replies and "addSheet" in replies[0]:
                    sheet_gid = int(replies[0]["addSheet"]["properties"]["sheetId"])

            safe_tab_ref = "'" + tab_title.replace("'", "''") + "'"
            end_col = _col_index_to_letter(len(APPROVED_SHEET_HEADERS))
            clear_range = urllib.parse.quote(f"{safe_tab_ref}!A:{end_col}", safe="")
            clear_resp = await client.post(
                f"{SHEETS_API_BASE}/{sheet_id}/values/{clear_range}:clear",
                headers=headers,
                json={},
            )
            if clear_resp.status_code >= 400:
                raise RuntimeError(_format_google_api_error(clear_resp, service_email))

            write_range = urllib.parse.quote(f"{safe_tab_ref}!A1:{end_col}{len(values)}", safe="")
            write_resp = await client.put(
                f"{SHEETS_API_BASE}/{sheet_id}/values/{write_range}",
                params={"valueInputOption": "RAW"},
                headers=headers,
                json={"range": f"{safe_tab_ref}!A1:{end_col}{len(values)}", "majorDimension": "ROWS", "values": values},
            )
            if write_resp.status_code >= 400:
                raise RuntimeError(_format_google_api_error(write_resp, service_email))

            if sheet_gid is not None:
                style_requests = [
                    {
                        "updateSheetProperties": {
                            "properties": {"sheetId": sheet_gid, "gridProperties": {"frozenRowCount": 1}},
                            "fields": "gridProperties.frozenRowCount",
                        }
                    },
                    {
                        "repeatCell": {
                            "range": {
                                "sheetId": sheet_gid,
                                "startRowIndex": 0,
                                "endRowIndex": 1,
                                "startColumnIndex": 0,
                                "endColumnIndex": len(APPROVED_SHEET_HEADERS),
                            },
                            "cell": {
                                "userEnteredFormat": {
                                    "backgroundColor": {"red": 0.86, "green": 0.15, "blue": 0.15},
                                    "textFormat": {
                                        "bold": True,
                                        "foregroundColor": {"red": 1.0, "green": 1.0, "blue": 1.0},
                                    },
                                }
                            },
                            "fields": "userEnteredFormat(backgroundColor,textFormat)",
                        }
                    },
                    {
                        "autoResizeDimensions": {
                            "dimensions": {
                                "sheetId": sheet_gid,
                                "dimension": "COLUMNS",
                                "startIndex": 0,
                                "endIndex": len(APPROVED_SHEET_HEADERS),
                            }
                        }
                    },
                ]
                await client.post(
                    f"{SHEETS_API_BASE}/{sheet_id}:batchUpdate",
                    headers=headers,
                    json={"requests": style_requests},
                )

    if webhook_url:
        await _post_webhook_sync(webhook_url, tournament, tab_title, sheet_id, rows)

    full_tab_url = canonical_url
    if canonical_url and sheet_gid is not None:
        full_tab_url = f"{canonical_url}#gid={sheet_gid}"

    return {
        "ok": True,
        "tournamentId": tid,
        "spreadsheetId": sheet_id,
        "sheetUrl": full_tab_url,
        "tabTitle": tab_title,
        "sheetGid": sheet_gid,
        "rowCount": len(rows),
        "lastSyncedAt": int(time.time() * 1000),
        "lastError": "",
    }


def _xlsx_tab_names(tournaments: List[Dict[str, Any]]) -> Dict[str, str]:
    """Excel limits worksheet names to 31 characters and forbids []:*?/\\."""
    used: set[str] = set()
    names: Dict[str, str] = {}
    for t in tournaments:
        tid = str(t.get("id", ""))
        if not tid:
            continue
        base = _sanitize_tab_title(t.get("title") or f"Tournament {tid}", fallback=f"T_{tid}", max_len=28)
        candidate = base[:31]
        idx = 2
        while candidate.lower() in used:
            suffix = f"_{idx}"
            candidate = f"{base[: max(1, 31 - len(suffix))]}{suffix}"
            idx += 1
        used.add(candidate.lower())
        names[tid] = candidate
    return names


def _build_sheet_xml(headers: List[str], rows: List[List[Any]]) -> bytes:
    all_rows = [headers] + rows
    col_widths = [max(len(str(h)), 10) for h in headers]
    for r in rows:
        for c_idx, val in enumerate(r):
            if c_idx < len(col_widths):
                col_widths[c_idx] = min(48, max(col_widths[c_idx], len(str(val or "")) + 3))

    cols_xml = "".join(
        f'<col min="{i}" max="{i}" width="{w}" customWidth="1"/>'
        for i, w in enumerate(col_widths, start=1)
    )

    row_parts: List[str] = []
    for r_idx, row in enumerate(all_rows, start=1):
        style_attr = ' s="1"' if r_idx == 1 else ""
        cells: List[str] = []
        for c_idx, val in enumerate(row, start=1):
            ref = f"{_col_index_to_letter(c_idx)}{r_idx}"
            if isinstance(val, (int, float)) and not isinstance(val, bool) and r_idx > 1:
                cells.append(f'<c r="{ref}" t="n"{style_attr}><v>{val}</v></c>')
            else:
                text = xml_escape(str(val if val is not None else ""))
                cells.append(f'<c r="{ref}" t="inlineStr"{style_attr}><is><t xml:space="preserve">{text}</t></is></c>')
        row_parts.append(f'<row r="{r_idx}">{"".join(cells)}</row>')

    xml_str = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<sheetViews><sheetView workbookViewId="0">'
        '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
        '</sheetView></sheetViews>'
        f'<cols>{cols_xml}</cols>'
        f'<sheetData>{"".join(row_parts)}</sheetData>'
        '</worksheet>'
    )
    return xml_str.encode("utf-8")


def build_approved_xlsx_bytes(
    tournaments: List[Dict[str, Any]],
    registrations: List[Dict[str, Any]],
    tournament_id_filter: str = "",
) -> bytes:
    """Build a valid multi-tab .xlsx workbook using pure Python stdlib."""
    selected = [
        t for t in tournaments
        if not tournament_id_filter or str(t.get("id", "")) == str(tournament_id_filter)
    ]
    if not selected:
        selected = [{"id": tournament_id_filter or "0", "title": "Approved Players", "game": "", "schedule": "", "prize": "", "entryFee": ""}]

    tab_map = _xlsx_tab_names(selected)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        override_parts: List[str] = [
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>',
            '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>',
        ]
        sheet_defs: List[str] = []
        rel_defs: List[str] = [
            '<Relationship Id="rIdStyles" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
        ]

        for idx, t in enumerate(selected, start=1):
            tid = str(t.get("id", ""))
            tab_name = xml_escape(tab_map.get(tid) or f"Tournament_{idx}")
            rows = build_approved_rows_for_tournament(t, registrations)
            sheet_xml = _build_sheet_xml(APPROVED_SHEET_HEADERS, rows)
            zf.writestr(f"xl/worksheets/sheet{idx}.xml", sheet_xml)
            override_parts.append(
                f'<Override PartName="/xl/worksheets/sheet{idx}.xml" '
                'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            )
            sheet_defs.append(f'<sheet name="{tab_name}" sheetId="{idx}" r:id="rId{idx}"/>')
            rel_defs.append(
                f'<Relationship Id="rId{idx}" '
                'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
                f'Target="worksheets/sheet{idx}.xml"/>'
            )

        content_types = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            + "".join(override_parts)
            + "</Types>"
        )
        root_rels = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
            "</Relationships>"
        )
        workbook_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            f'<sheets>{"".join(sheet_defs)}</sheets>'
            "</workbook>"
        )
        workbook_rels = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            + "".join(rel_defs)
            + "</Relationships>"
        )
        styles_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<fonts count="2">'
            '<font><sz val="11"/><name val="Calibri"/></font>'
            '<font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font>'
            "</fonts>"
            '<fills count="3">'
            '<fill><patternFill patternType="none"/></fill>'
            '<fill><patternFill patternType="gray125"/></fill>'
            '<fill><patternFill patternType="solid"><fgColor rgb="FFDC2626"/></patternFill></fill>'
            "</fills>"
            '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
            '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
            '<cellXfs count="2">'
            '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
            '<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"/>'
            "</cellXfs>"
            "</styleSheet>"
        )

        zf.writestr("[Content_Types].xml", content_types.encode("utf-8"))
        zf.writestr("_rels/.rels", root_rels.encode("utf-8"))
        zf.writestr("xl/workbook.xml", workbook_xml.encode("utf-8"))
        zf.writestr("xl/_rels/workbook.xml.rels", workbook_rels.encode("utf-8"))
        zf.writestr("xl/styles.xml", styles_xml.encode("utf-8"))

    return buf.getvalue()
