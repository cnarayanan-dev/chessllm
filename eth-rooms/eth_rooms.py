#!/usr/bin/env python3
"""Find free ETH Zurich rooms for a day and time window.

Uses ETH's public room info API (no login):
  rooms:    https://ethz.ch/bin/ethz/roominfo?path=/rooms
  bookings: https://ethz.ch/bin/ethz/roominfo?path=/rooms/<BLDG FLOOR ROOM>/allocations&from=YYYY-MM-DD&to=YYYY-MM-DD

Commands:
  python3 eth_rooms.py fetch --days 14              # download a snapshot to data.json
  python3 eth_rooms.py free --day 2026-11-24 --start 10:00 --end 12:00 --campus H
  python3 eth_rooms.py free --day tomorrow --start 14:00 --end 16:00 --building HCI
  python3 eth_rooms.py page                          # write free_rooms.html (offline filter UI)

Only the Python standard library is needed.
"""
import argparse
import datetime as dt
import json
import sys
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

API = "https://ethz.ch/bin/ethz/roominfo"
HERE = Path(__file__).resolve().parent
DATA = HERE / "data.json"

# Room types a student can sit and work in. Labs, exhibition and outdoor areas are left out.
STUDY_TYPES = {
    "Seminare / Kurse", "Hörsaal", "Computer", "Übungen", "Zeichnen",
    "Mehrzweckraum", "Schulungsraum", "Sitzungszimmer",
}
CAMPUSES = {"H": "Hönggerberg", "Z": "Zentrum"}


def get_json(path, **params):
    q = urllib.parse.urlencode({"path": path, **params}, safe="/")
    req = urllib.request.Request(f"{API}?{q}", headers={"User-Agent": "eth-free-rooms/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def to_int(v):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def room_id(r):
    return f"{r['building']} {r['floor']} {r['room']}"


def fetch(days, workers=12, all_types=False):
    rooms = get_json("/rooms")
    rooms = [r for r in rooms if r["area"] in CAMPUSES and (all_types or r["type"] in STUDY_TYPES)]
    start = dt.date.today()
    end = start + dt.timedelta(days=days)

    def bookings(r):
        try:
            allocs = get_json(f"/rooms/{room_id(r)}/allocations",
                              **{"from": start.isoformat(), "to": end.isoformat()})
        except Exception as e:  # one bad room must not sink the whole snapshot
            print(f"  skipped {room_id(r)}: {e}", file=sys.stderr)
            return None
        out = []
        for a in allocs:
            ev = (a.get("belegungsserie") or {}).get("veranstaltung") or {}
            if ev.get("findetStatt") == 0:  # cancelled
                continue
            out.append([a["date_from"][:16], a["date_to"][:16], ev.get("allocationTitle") or ""])
        return out

    print(f"Fetching bookings for {len(rooms)} rooms, {start} to {end} ...", file=sys.stderr)
    with ThreadPoolExecutor(workers) as pool:
        results = list(pool.map(bookings, rooms))

    data = {
        "fetched": dt.datetime.now().isoformat(timespec="minutes"),
        "from": start.isoformat(), "to": end.isoformat(),
        "rooms": [
            {"id": room_id(r), "building": r["building"], "campus": r["area"],
             "type": r["type"], "seats": to_int(r.get("seats")), "bookings": b}
            for r, b in zip(rooms, results) if b is not None
        ],
    }
    DATA.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")))
    print(f"Saved {len(data['rooms'])} rooms to {DATA}", file=sys.stderr)


def parse_day(s):
    s = s.lower()
    today = dt.date.today()
    if s == "today":
        return today
    if s == "tomorrow":
        return today + dt.timedelta(days=1)
    names = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
    if s[:3] in names:  # next occurrence of that weekday, today included
        return today + dt.timedelta(days=(names.index(s[:3]) - today.weekday()) % 7)
    return dt.date.fromisoformat(s)


def free_rooms(data, day, start, end, campus=None, buildings=None, min_seats=0):
    """Rooms with no booking overlapping [day start, day end), plus when they next get busy."""
    lo, hi = f"{day}T{start}", f"{day}T{end}"
    out = []
    for r in data["rooms"]:
        if campus and r["campus"] != campus:
            continue
        if buildings and r["building"] not in buildings:
            continue
        if (r["seats"] or 0) < min_seats:
            continue
        if any(b[0] < hi and b[1] > lo for b in r["bookings"]):
            continue
        later = sorted(b[0] for b in r["bookings"] if b[0].startswith(str(day)) and b[0] >= hi)
        out.append({**r, "free_until": later[0][11:] if later else "end of day"})
    return sorted(out, key=lambda r: (r["building"], r["id"]))


def load():
    if not DATA.exists():
        sys.exit("No data.json yet. Run: python3 eth_rooms.py fetch")
    return json.loads(DATA.read_text())


def cmd_free(a):
    data = load()
    day = parse_day(a.day)
    if not (data["from"] <= day.isoformat() < data["to"]):
        print(f"Warning: {day} is outside the snapshot ({data['from']} to {data['to']}). "
              f"Run fetch again.", file=sys.stderr)
    buildings = {b.upper() for b in a.building} if a.building else None
    rooms = free_rooms(data, day, a.start, a.end, a.campus, buildings, a.min_seats)
    where = CAMPUSES.get(a.campus, "all campuses") if a.campus else "all campuses"
    print(f"{len(rooms)} free rooms on {day:%a %d %b} {a.start}-{a.end}, {where}"
          f" (data from {data['fetched']})\n")
    for r in rooms:
        print(f"  {r['id']:<16} {str(r['seats'] or '?'):>4} seats  {r['type']:<18} free until {r['free_until']}")


def cmd_page(a):
    data = load()
    tpl = (HERE / "page_template.html").read_text()
    out = HERE / "free_rooms.html"
    out.write_text(tpl.replace("/*DATA*/null", json.dumps(data, ensure_ascii=False)))
    print(f"Wrote {out}. Open it in a browser.")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch", help="download a snapshot of bookings")
    f.add_argument("--days", type=int, default=14)
    f.add_argument("--all-types", action="store_true", help="keep labs, exhibition areas etc.")
    q = sub.add_parser("free", help="list free rooms")
    q.add_argument("--day", default="today", help="YYYY-MM-DD, today, tomorrow or a weekday like wed")
    q.add_argument("--start", required=True, help="HH:MM")
    q.add_argument("--end", required=True, help="HH:MM")
    q.add_argument("--campus", choices=list(CAMPUSES), help="H = Hönggerberg, Z = Zentrum")
    q.add_argument("--building", nargs="*", help="e.g. HCI HIL HPH")
    q.add_argument("--min-seats", type=int, default=0)
    sub.add_parser("page", help="write free_rooms.html with the snapshot built in")
    a = p.parse_args()
    if a.cmd == "fetch":
        fetch(a.days, all_types=a.all_types)
    elif a.cmd == "free":
        cmd_free(a)
    else:
        cmd_page(a)


if __name__ == "__main__":
    main()
