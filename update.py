"""Auto-update dashboard IPL 2026 YouTube Insight (dijalankan GitHub Actions tiap Rabu).

Menarik view live/replay IPL 2026 dari 4 kanal YouTube, lalu mengganti data
di index.html. Kalau hasil tarikan terlihat tidak lengkap (misalnya YouTube
memblokir), data lama dipertahankan supaya dashboard tidak rusak.
"""
import json, re, sys
from datetime import datetime, timezone, timedelta
from pathlib import Path
import yt_dlp

HERE = Path(__file__).resolve().parent
CACHE_FILE = HERE / "ipl_cache.json"
INDEX = HERE / "index.html"
BULAN = ["Januari","Februari","Maret","April","Mei","Juni","Juli","Agustus","September","Oktober","November","Desember"]

CHANNELS = {
    "IPL Official": "https://www.youtube.com/@IndonesianPadelLeague/streams",
    "GOERS": "https://www.youtube.com/@goerschannel/streams",
    "PB Padel": "https://www.youtube.com/@PBPadelIndonesia/streams",
    "House of Amartha": "https://www.youtube.com/@HOA.Creativelab/streams",
}

# Nama tim -> pola regex di judul video
TEAMS = {
    "Aubry": r"\bAUBRY\b",
    "Rosiade": r"\bROSIADE\b",
    "AAS": r"\bAAS\b",
    "Yasika": r"\bYASIKA\b",
    "Dewa United": r"\bDEWA\b",
    "Exodia": r"\bEXODIA\b",
    "ONIC": r"\bONIC\b",
    "ASC": r"\bASC\b",
    "Blacksteel": r"\bBLACKSTEEL\b",
    "Belio Midnight": r"\bBELIO\b",
}
FOCUS_TEAM = "Aubry"
MATCH_WINDOW_SEC = 2 * 24 * 3600  # video dari kanal beda dianggap laga sama jika selisih <= 2 hari


def is_ipl(title: str) -> bool:
    t = title.upper()
    return ("PADEL LEAGUE" in t) and ("2026" in t)


def teams_in(title: str):
    t = title.upper()
    found = [name for name, pat in TEAMS.items() if re.search(pat, t)]
    return found if len(found) == 2 else None


def match_week(title: str):
    m = re.search(r"MATCH\s*WEEK\s*(\d+)", title.upper())
    return int(m.group(1)) if m else None


def load_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


# ---------------------------------------------------------------- fetch
def fetch_channel(url):
    """Daftar stream (cepat, tanpa buka tiap video)."""
    opts = {"extract_flat": "in_playlist", "quiet": True, "skip_download": True,
            "ignoreerrors": True, "playlistend": 400}
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False) or {}
    return [e for e in (info.get("entries") or []) if e]


def fetch_video(video_id):
    """Detail satu video (tanggal + view akurat). Dipakai untuk video baru saja."""
    opts = {"quiet": True, "skip_download": True, "ignoreerrors": True}
    with yt_dlp.YoutubeDL(opts) as ydl:
        return ydl.extract_info(f"https://www.youtube.com/watch?v={video_id}", download=False) or {}


def collect():
    cache = load_json(CACHE_FILE, {})  # video_id -> {timestamp, ...}
    videos = []
    for chan, url in CHANNELS.items():
        print(f"  - {chan} ...", flush=True)
        try:
            entries = fetch_channel(url)
        except Exception as ex:
            print(f"    gagal: {ex}")
            continue
        for e in entries:
            title = e.get("title") or ""
            if not is_ipl(title):
                continue
            pair = teams_in(title)
            if not pair:
                continue
            live = e.get("live_status")
            if live in ("is_upcoming", "is_live"):
                continue
            vid = e.get("id")
            views = e.get("view_count")
            c = cache.get(vid)
            if c is None or views is None:
                d = fetch_video(vid)
                if d.get("live_status") in ("is_upcoming", "is_live"):
                    continue
                c = {"timestamp": d.get("release_timestamp") or d.get("timestamp") or 0}
                cache[vid] = c
                if views is None:
                    views = d.get("view_count") or 0
            videos.append({
                "id": vid, "channel": chan, "title": title, "views": int(views or 0),
                "teams": sorted(pair), "mw": match_week(title), "ts": c["timestamp"],
            })
    CACHE_FILE.write_text(json.dumps(cache), encoding="utf-8")
    return videos


# ---------------------------------------------------------------- aggregate
def group_matches(videos):
    matches = []
    for v in sorted(videos, key=lambda x: x["ts"]):
        target = None
        for m in matches:
            if m["teams"] == v["teams"] and abs(m["ts"] - v["ts"]) <= MATCH_WINDOW_SEC \
                    and v["channel"] not in m["by_channel"]:
                target = m
                break
        if target is None:
            target = {"teams": v["teams"], "ts": v["ts"], "mw": v["mw"], "by_channel": {}, "videos": []}
            matches.append(target)
        target["by_channel"][v["channel"]] = target["by_channel"].get(v["channel"], 0) + v["views"]
        target["videos"].append(v["id"])
        if target["mw"] is None and v["mw"] is not None:
            target["mw"] = v["mw"]
    for m in matches:
        m["total"] = sum(m["by_channel"].values())
        m["date"] = datetime.fromtimestamp(m["ts"], tz=timezone.utc).strftime("%Y-%m-%d") if m["ts"] else ""
    return matches


def summarize(matches):
    teams = {t: {"team": t, "total": 0, "matches": 0} for t in TEAMS}
    for m in matches:
        for t in m["teams"]:
            teams[t]["total"] += m["total"]
            teams[t]["matches"] += 1
    for t in teams.values():
        t["avg"] = round(t["total"] / t["matches"]) if t["matches"] else 0
    by_total = sorted(teams.values(), key=lambda x: -x["total"])
    by_avg = sorted(teams.values(), key=lambda x: -x["avg"])
    channels = {}
    for m in matches:
        for c, v in m["by_channel"].items():
            channels[c] = channels.get(c, 0) + v
    weeks = {}
    for m in matches:
        if m["mw"]:
            weeks[m["mw"]] = weeks.get(m["mw"], 0) + m["total"]
    return {
        "updated": "",
        "total_views": sum(m["total"] for m in matches),
        "n_matches": len(matches),
        "by_total": by_total, "by_avg": by_avg,
        "channels": dict(sorted(channels.items(), key=lambda x: -x[1])),
        "weeks": dict(sorted(weeks.items())),
        "matches": sorted(matches, key=lambda m: -m["ts"]),
        "focus": FOCUS_TEAM,
    }



def tanggal_wib():
    n = datetime.now(timezone(timedelta(hours=7)))
    return f"{n.day} {BULAN[n.month-1]} {n.year}, {n:%H.%M} WIB"


def main():
    html = INDEX.read_text(encoding="utf-8")
    m = re.search(r"const D=(\{.*?\});\n", html, re.S)
    old = json.loads(m.group(1))
    videos = collect()
    (HERE / "videos.json").write_text(json.dumps(sorted(videos, key=lambda v: v["ts"]), ensure_ascii=False, indent=1), encoding="utf-8")
    s = summarize(group_matches(videos))
    s["updated"] = tanggal_wib()
    print(f"Video: {len(videos)} | laga: {s['n_matches']} (lama {old['n_matches']}) | "
          f"total view: {s['total_views']:,} (lama {old['total_views']:,})")
    if s["n_matches"] < old["n_matches"] or s["total_views"] < 0.95 * old["total_views"]:
        print("Hasil tarikan lebih kecil dari data lama (kemungkinan YouTube membatasi). "
              "Data lama dipertahankan.")
        return 0
    new = html[:m.start(1)] + json.dumps(s, ensure_ascii=False) + html[m.end(1):]
    INDEX.write_text(new, encoding="utf-8")
    print("index.html diperbarui:", s["updated"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
