"""Auto-update dashboard IPL 2026 YouTube Insight (dijalankan GitHub Actions tiap Rabu).

Menarik view live/replay IPL 2026 dari 4 kanal YouTube, lalu mengganti data
di index.html. Kalau hasil tarikan terlihat tidak lengkap (misalnya YouTube
memblokir), data lama dipertahankan supaya dashboard tidak rusak.
"""
import json, os, re, sys
from datetime import datetime, timezone, timedelta
from pathlib import Path
import yt_dlp

HERE = Path(__file__).resolve().parent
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
    """Tarik daftar replay tiap kanal. Urutan daftar (terbaru dulu) disimpan sebagai pos."""
    videos = []
    for chan, url in CHANNELS.items():
        print(f"  - {chan} ...", flush=True)
        try:
            entries = fetch_channel(url)
        except Exception as ex:
            print(f"    gagal: {ex}")
            continue
        n = 0
        for pos, e in enumerate(entries):
            title = e.get("title") or ""
            if not is_ipl(title):
                continue
            pair = ordered_teams(title, TEAMS)
            if not pair:
                continue
            if e.get("live_status") in ("is_upcoming", "is_live"):
                continue
            views = e.get("view_count")
            if views is None:
                views = (fetch_video(e.get("id")) or {}).get("view_count") or 0
            videos.append({"id": e.get("id"), "channel": chan, "title": title, "views": int(views or 0),
                           "home": pair[0], "away": pair[1], "mw": match_week(title), "pos": pos})
            n += 1
        print(f"    {n} video IPL")
    return videos


# ---------------------------------------------------------------- aggregate
def ordered_teams(title, TEAMS):
    t = title.upper(); found = []
    for name, pat in TEAMS.items():
        m = re.search(pat, t)
        if m: found.append((m.start(), name))
    found.sort()
    return [n for _, n in found] if len(found) == 2 else None

def group_by_key(videos):
    """videos: dicts with channel, home, away, mw, views, pos (0 = newest in that channel)."""
    # 1) infer missing MW inside each channel from neighbours in upload order
    by_chan = {}
    for v in videos: by_chan.setdefault(v["channel"], []).append(v)
    # MW known per ordered pair from titled channels
    known = {}
    for v in videos:
        if v["mw"]: known.setdefault((v["home"], v["away"]), set()).add(v["mw"])
    for v in videos:
        if not v["mw"] and len(known.get((v["home"], v["away"]), ())) == 1:
            v["mw"] = next(iter(known[(v["home"], v["away"])]))
    for lst in by_chan.values():
        lst.sort(key=lambda v: v["pos"])
        for i, v in enumerate(lst):
            if v["mw"]: continue
            newer = next((x["mw"] for x in reversed(lst[:i]) if x["mw"]), None)
            older = next((x["mw"] for x in lst[i+1:] if x["mw"]), None)
            if newer and older:
                if newer == older: v["mw"] = newer
                elif newer - older == 2: v["mw"] = older + 1
            elif older and not newer: v["mw"] = older  # newest videos
            elif newer and not older and newer == 1: v["mw"] = 1
    # 2) group by ordered pair (+ MW when pair repeats with same home team)
    matches = {}
    for v in videos:
        key = (v["home"], v["away"])
        m = matches.setdefault(key, {"teams": [v["home"], v["away"]], "mw": v["mw"], "by_channel": {}, "videos": []})
        if m["mw"] is None and v["mw"]: m["mw"] = v["mw"]
        m["by_channel"][v["channel"]] = m["by_channel"].get(v["channel"], 0) + v["views"]
        m["videos"].append(v["id"])
    out = list(matches.values())
    for m in out:
        m["total"] = sum(m["by_channel"].values()); m["ts"] = (m["mw"] or 0); m["date"] = ""
    return out


def group_matches(videos):
    return group_by_key(videos)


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
        "matches": sorted(matches, key=lambda m: -(m["mw"] or 0)),
        "focus": FOCUS_TEAM,
    }



def tanggal_wib():
    n = datetime.now(timezone(timedelta(hours=7)))
    return f"{n.day} {BULAN[n.month-1]} {n.year}, {n:%H.%M} WIB"


def update_views(html):
    m = re.search(r"const D=(\{.*?\});\n", html, re.S)
    old = json.loads(m.group(1))
    today = tanggal_wib().split(",")[0]
    if os.environ.get("EVENT") == "schedule" and str(old.get("updated", "")).startswith(today + ","):
        print(f"Sudah ter-update hari ini ({old['updated']}). Jadwal cadangan dilewati.")
        return html, False
    videos = collect()
    (HERE / "videos.json").write_text(json.dumps(videos, ensure_ascii=False, indent=1), encoding="utf-8")
    matches = group_matches(videos)
    # MW resmi dari jadwal situs IPL (judul YouTube kadang salah tulis MW)
    lm = re.search(r"const L=(\{.*?\});\n", html, re.S)
    if lm:
        sch = {(r["home"], r["away"]): r["week"] for r in json.loads(lm.group(1)).get("schedule", [])}
        for mt in matches:
            wk = sch.get(tuple(mt["teams"]))
            if wk and wk != mt["mw"]:
                print(f"  MW {' vs '.join(mt['teams'])}: judul {mt['mw']} -> jadwal resmi {wk}")
                mt["mw"] = wk
            mt["ts"] = mt["mw"] or 0
    s = summarize(matches)
    s["updated"] = tanggal_wib()
    print(f"Video: {len(videos)} | laga: {s['n_matches']} (lama {old['n_matches']}) | "
          f"total view: {s['total_views']:,} (lama {old['total_views']:,})")
    if s["n_matches"] < 0.9 * old["n_matches"] or s["total_views"] < 0.95 * old["total_views"]:
        print("Hasil tarikan view lebih kecil dari data lama. Data view lama dipertahankan.")
        return html, True
    for ch, v in old.get("channels", {}).items():
        if s["channels"].get(ch, 0) < 0.9 * v:
            print(f"Data kanal {ch} turun jauh ({s['channels'].get(ch, 0):,} vs {v:,}). Data view lama dipertahankan.")
            return html, True
    return html[:m.start(1)] + json.dumps(s, ensure_ascii=False) + html[m.end(1):], True


def update_league(html):
    from scrape_league import collect_league
    m = re.search(r"const L=(\{.*?\});\n", html, re.S)
    old = json.loads(m.group(1)) if m else {}
    new = collect_league()
    L = dict(old)
    L.setdefault("ok", {})
    if new["ok"].get("skor") and len([f for f in new["fixtures"] if f["done"]]) >= len([f for f in old.get("fixtures", []) if f.get("done")]):
        for k in ("fixtures", "standings", "players"):
            L[k] = new[k]
        L["skor_updated"] = tanggal_wib()
    else:
        print("Data SKOR lama dipertahankan.")
    if new["ok"].get("jadwal") and len(new["schedule"]) >= 0.8 * len(old.get("schedule", [])):
        L["schedule"] = new["schedule"]
        L["jadwal_updated"] = tanggal_wib()
    else:
        print("Data jadwal lama dipertahankan.")
    L["ok"] = new["ok"]
    js = json.dumps(L, ensure_ascii=False)
    if m:
        return html[:m.start(1)] + js + html[m.end(1):]
    return html.replace("<script>\nconst D=", "<script>\nconst L=" + js + ";\nconst D=", 1)


def main():
    html = INDEX.read_text(encoding="utf-8")
    html, ran = update_views(html)
    if ran:
        try:
            html = update_league(html)
        except Exception as ex:
            print("Update data liga gagal:", ex)
    INDEX.write_text(html, encoding="utf-8")
    print("Selesai.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
