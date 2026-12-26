"""Generic, swappable tool registry backed by mock_data.json.

Adding a new tool is a 5-line change:
    @register_tool(
        name="my_tool",
        description="What it does",
        parameters={"x": {"type": "string", "description": "Input"}},
        required=["x"],
    )
    def my_tool(x: str) -> dict:
        return {"ok": True, "x": x}
"""

from datetime import date
import json
import os
from pathlib import Path
import re
import threading
from typing import Callable

BASE_DIR = Path(__file__).resolve().parent
DATA_PATH = BASE_DIR / "mock_data.json"
_LOCK = threading.Lock()

TOOL_SCHEMAS: list[dict] = []
_TOOL_FUNCS: dict[str, Callable] = {}


def register_tool(
    name: str,
    description: str,
    parameters: dict,
    required: list[str] | None = None,
):
    """Decorator to register a Python function as an LLM-callable tool."""
    schema = {
        "name": name,
        "description": description,
        "parameters": {
            "type": "object",
            "properties": parameters,
            "required": required or [],
        },
    }

    def decorator(func: Callable) -> Callable:
        TOOL_SCHEMAS.append(schema)
        _TOOL_FUNCS[name] = func
        return func

    return decorator


def load_data() -> list[dict]:
    if not DATA_PATH.is_file():
        return []
    try:
        with open(DATA_PATH, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except (OSError, json.JSONDecodeError):
        return []


def _save_data_atomic(records: list[dict]) -> None:
    tmp = DATA_PATH.with_suffix(f".json.{os.getpid()}.{threading.get_ident()}.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(records, f, indent=2, ensure_ascii=False)
    os.replace(tmp, DATA_PATH)


def _next_id(records: list[dict]) -> str:
    max_num = 100
    for rec in records:
        m = re.search(r"(\d+)$", str(rec.get("id", "")))
        if m:
            max_num = max(max_num, int(m.group(1)))
    return f"REC-{max_num + 1}"


# ---------- Built-in generic example tools ----------

@register_tool(
    name="save_note",
    description="Save a short note into mock_data.json and return the saved record with its generated ID.",
    parameters={
        "title": {"type": "string", "description": "Short title for the note."},
        "content": {"type": "string", "description": "Body text of the note."},
    },
    required=["title", "content"],
)
def save_note(title: str, content: str) -> dict:
    clean_title = str(title or "").strip()
    clean_content = str(content or "").strip()
    if not clean_title or not clean_content:
        return {"saved": False, "error": "Both title and content are required."}
    with _LOCK:
        records = load_data()
        record = {
            "id": _next_id(records),
            "title": clean_title,
            "content": clean_content,
            "created_at": date.today().isoformat(),
        }
        records.append(record)
        _save_data_atomic(records)
    return {"saved": True, "record": record}


@register_tool(
    name="lookup_record",
    description="Search mock_data.json by record ID, title, or content (case-insensitive substring match).",
    parameters={
        "query": {"type": "string", "description": "ID or keyword to search for."},
    },
    required=["query"],
)
def lookup_record(query: str) -> dict:
    q = str(query or "").strip().lower()
    with _LOCK:
        records = load_data()
    if not q:
        return {"query": query, "count": len(records), "matches": records[:10]}
    matches = [
        r for r in records
        if q in str(r.get("id", "")).lower()
        or q in str(r.get("title", "")).lower()
        or q in str(r.get("content", "")).lower()
    ]
    return {"query": query, "count": len(matches), "matches": matches}


def execute_tool(name: str, args: dict | None) -> dict:
    """Safely execute a registered tool and return a JSON-serializable dict."""
    func = _TOOL_FUNCS.get(name)
    if func is None:
        return {"error": f"Unknown tool: {name}"}
    if not isinstance(args, dict):
        args = {}
    try:
        return func(**args)
    except TypeError as exc:
        return {"error": f"Invalid arguments for {name}: {exc}"}
    except Exception as exc:
        return {"error": f"Tool {name} failed: {exc}"}
