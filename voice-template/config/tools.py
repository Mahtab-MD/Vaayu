"""Real working function-calling tools backed by data/records.json."""

from datetime import date
import json
import os
import re
import threading
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
RECORDS_PATH = BASE_DIR / "data" / "records.json"
_LOCK = threading.Lock()

TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "lookup_record",
            "description": "Search existing records by record ID (e.g., REQ-101), person name, or topic. Case-insensitive substring match.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "ID, name, or topic keyword to search for.",
                    }
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "save_record",
            "description": "Create and persist a new request/record in data/records.json and return the saved record with its generated ID.",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {
                        "type": "string",
                        "description": "Full or first name of the requester.",
                    },
                    "topic": {
                        "type": "string",
                        "description": "Short description of the request or issue.",
                    },
                    "notes": {
                        "type": "string",
                        "description": "Optional extra notes or details.",
                    },
                },
                "required": ["name", "topic"],
            },
        },
    },
]


def load_records() -> list[dict]:
    """Read all records from data/records.json (returning [] if missing)."""
    if not RECORDS_PATH.is_file():
        return []
    try:
        with open(RECORDS_PATH, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except (OSError, json.JSONDecodeError):
        return []


def _write_records_atomic(records: list[dict]) -> None:
    RECORDS_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = RECORDS_PATH.with_suffix(f".json.{os.getpid()}.{threading.get_ident()}.tmp")
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(records, f, indent=2, ensure_ascii=False)
    os.replace(tmp_path, RECORDS_PATH)


def _next_record_id(records: list[dict]) -> str:
    max_num = 100
    for rec in records:
        rid = str(rec.get("id", ""))
        m = re.search(r"(\d+)$", rid)
        if m:
            max_num = max(max_num, int(m.group(1)))
    return f"REQ-{max_num + 1}"


def lookup_record(query: str) -> dict:
    q = str(query or "").strip().lower()
    with _LOCK:
        records = load_records()
    if not q:
        return {"query": query, "count": len(records), "matches": records[:10]}
    matches = [
        r for r in records
        if q in str(r.get("id", "")).lower()
        or q in str(r.get("name", "")).lower()
        or q in str(r.get("topic", "")).lower()
        or q in str(r.get("notes", "")).lower()
        or q in str(r.get("status", "")).lower()
    ]
    return {"query": query, "count": len(matches), "matches": matches}


def save_record(name: str, topic: str, notes: str = "") -> dict:
    clean_name = str(name or "").strip()
    clean_topic = str(topic or "").strip()
    clean_notes = str(notes or "").strip()
    if not clean_name or not clean_topic:
        return {"error": "Both 'name' and 'topic' are required to save a record."}
    with _LOCK:
        records = load_records()
        new_record = {
            "id": _next_record_id(records),
            "name": clean_name,
            "topic": clean_topic,
            "status": "Open",
            "notes": clean_notes,
            "created_at": date.today().isoformat(),
        }
        records.append(new_record)
        _write_records_atomic(records)
    return {"saved": True, "record": new_record}


def execute_tool(name: str, args: dict) -> dict:
    """Dispatch a tool call by name and return a JSON-serializable result dict."""
    if not isinstance(args, dict):
        args = {}
    if name == "lookup_record":
        return lookup_record(args.get("query", ""))
    if name == "save_record":
        return save_record(
            name=args.get("name", ""),
            topic=args.get("topic", ""),
            notes=args.get("notes", ""),
        )
    return {"error": f"Unknown tool: {name}"}
