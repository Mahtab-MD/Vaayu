r"""Reset mock_data.json to the clean 6 demo seed reports and clear sessions.json.

Usage:
    .\.venv\Scripts\python.exe scripts\reset_demo_data.py [--force]
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile
import time

ROOT = Path(__file__).resolve().parent.parent
DATA_PATH = ROOT / "mock_data.json"
SESSIONS_PATH = ROOT / "sessions.json"

SEED_REPORTS = [
    {
        "id": "VY-AP-2026-0001",
        "sector": "housing",
        "village": "Gajuwaka",
        "mandal": "Gajuwaka",
        "house_no": "14-2-88",
        "area_locality": "Chinagantyada",
        "damage_summary": "Asbestos roof sheets blown off and rainwater entered two rooms.",
        "is_tenant_farmer": False,
        "filed_by_volunteer": False,
        "urgent": False,
        "possible_duplicate": False,
        "no_photo": False,
        "unlisted_locality": False,
        "status": "Received",
        "timestamp": "2026-12-29T06:15:00+05:30",
        "gps": {"lat": 17.6904, "lng": 83.2095},
    },
    {
        "id": "VY-AP-2026-0002",
        "sector": "agriculture",
        "village": "Bheemunipatnam",
        "mandal": "Bheemunipatnam",
        "house_no": "3-41",
        "area_locality": "Tagarapuvalasa Road",
        "damage_summary": "2 acres of paddy crop completely submerged in floodwater.",
        "is_tenant_farmer": True,
        "filed_by_volunteer": False,
        "urgent": False,
        "possible_duplicate": False,
        "no_photo": False,
        "unlisted_locality": False,
        "status": "Under review",
        "timestamp": "2026-12-29T06:40:00+05:30",
        "gps": {"lat": 17.8902, "lng": 83.4521},
    },
    {
        "id": "VY-AP-2026-0003",
        "sector": "health_relief",
        "village": "Anakapalli",
        "mandal": "Anakapalli",
        "house_no": "7-12",
        "area_locality": "Gavarapalem",
        "damage_summary": "Elderly resident injured by fallen tin sheet; urgent medical aid and food needed.",
        "is_tenant_farmer": False,
        "filed_by_volunteer": True,
        "urgent": True,
        "possible_duplicate": False,
        "no_photo": False,
        "unlisted_locality": False,
        "status": "Received",
        "timestamp": "2026-12-29T07:05:00+05:30",
        "gps": {"lat": 17.6896, "lng": 83.0024},
    },
    {
        "id": "VY-AP-2026-0004",
        "sector": "aquaculture",
        "village": "Kakinada Rural",
        "mandal": "Kakinada Rural",
        "house_no": "2-19",
        "area_locality": "Vakalapudi Bund",
        "damage_summary": "Saline storm water flooded 1.5 acres of shrimp pond after bund breach.",
        "is_tenant_farmer": False,
        "filed_by_volunteer": False,
        "urgent": False,
        "possible_duplicate": False,
        "no_photo": True,
        "unlisted_locality": False,
        "status": "Received",
        "timestamp": "2026-12-29T07:20:00+05:30",
        "gps": None,
    },
    {
        "id": "VY-AP-2026-0005",
        "sector": "fisheries",
        "village": "Kalingapatnam",
        "mandal": "Gara",
        "house_no": "1-09",
        "area_locality": "Old Jetty Hamlet",
        "damage_summary": "Wooden fishing boat hull cracked and two nylon nets washed away.",
        "is_tenant_farmer": False,
        "filed_by_volunteer": False,
        "urgent": False,
        "possible_duplicate": False,
        "no_photo": False,
        "unlisted_locality": False,
        "status": "Closed",
        "timestamp": "2026-12-29T07:35:00+05:30",
        "gps": {"lat": 18.3381, "lng": 84.1277},
    },
    {
        "id": "VY-AP-2026-0006",
        "sector": "agriculture",
        "village": "Bheemunipatnam",
        "mandal": "Bheemunipatnam",
        "house_no": "3-41",
        "area_locality": "Tagarapuvalasa Road",
        "damage_summary": "Follow-up report from family member for 2 acres waterlogged paddy.",
        "is_tenant_farmer": True,
        "filed_by_volunteer": True,
        "urgent": False,
        "possible_duplicate": True,
        "no_photo": False,
        "unlisted_locality": False,
        "status": "Received",
        "timestamp": "2026-12-29T07:50:00+05:30",
        "gps": {"lat": 17.8905, "lng": 83.4525},
    },
]


def _atomic_write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        last_err: Exception | None = None
        for attempt in range(5):
            try:
                os.replace(tmp_path, path)
                return
            except PermissionError as exc:
                last_err = exc
                time.sleep(0.05 * (attempt + 1))
        if last_err is not None:
            raise last_err
    except BaseException:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _load_existing_reports(path: Path) -> list[dict]:
    if not path.exists():
        return []
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError(f"{path.name} does not contain a JSON list.")
    return raw


def reset_demo_data(*, force: bool = False) -> int:
    seed_ids = {r["id"] for r in SEED_REPORTS}
    existing = _load_existing_reports(DATA_PATH)
    extra_ids = [
        str(r.get("id", "<missing-id>"))
        for r in existing
        if not isinstance(r, dict) or r.get("id") not in seed_ids
    ]

    if extra_ids and not force:
        print(
            f"[ABORT] {DATA_PATH.name} contains {len(extra_ids)} non-seed report(s): "
            f"{', '.join(extra_ids)}. Re-run with --force to back up and reset."
        )
        return 1

    if DATA_PATH.exists():
        ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        backup_path = DATA_PATH.with_name(f"mock_data.backup-{ts}.json")
        _atomic_write_text(backup_path, DATA_PATH.read_text(encoding="utf-8"))
        print(f"Backed up existing {DATA_PATH.name} to {backup_path.name}.")

    _atomic_write_text(DATA_PATH, json.dumps(SEED_REPORTS, indent=2, ensure_ascii=False) + "\n")
    _atomic_write_text(SESSIONS_PATH, "{}\n")
    print(f"Reset {DATA_PATH.name} to {len(SEED_REPORTS)} seed reports and cleared {SESSIONS_PATH.name}.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Reset mock_data.json to canonical demo seed reports.")
    parser.add_argument(
        "--force",
        action="store_true",
        help="Allow overwriting non-seed report IDs after writing a timestamped backup.",
    )
    args = parser.parse_args()
    return reset_demo_data(force=args.force)


if __name__ == "__main__":
    raise SystemExit(main())
