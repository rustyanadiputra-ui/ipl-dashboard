"""Tarik data pertandingan IPL 2026: hasil & pemain dari SKOR (API publik), jadwal dari situs resmi IPL.

Dipanggil oleh update.py. Mengembalikan dict `league`, atau None kalau sumbernya gagal.
"""
import html as htmlmod
import re
import time

import requests

SKOR = "https://event.skorapp.id/api"
JADWAL = "https://www.indonesianpadelleague.com/indonesian-padel-league/jadwal"
UA = {"User-Agent": "Mozilla/5.0 (dashboard IPL YouTube Insight; github actions)"}

TEAMS = {
    "Aubry": r"\bAUBRY\b", "Rosiade": r"\bROSIADE\b", "AAS": r"\bAAS\b", "Yasika": r"\bYASIKA\b",
    "Dewa United": r"\bDEWA\b", "Exodia": r"\bEXODIA\b", "ONIC": r"\bONIC\b", "ASC": r"\bASC\b",
    "Blacksteel": r"\bBLACK\s*STEEL\b", "Belio Midnight": r"\bBELIO\b",
}


def team_of(name):
    t = (name or "").upper()
    for k, pat in TEAMS.items():
        if re.search(pat, t):
            return k
    return name


def get(url, **kw):
    for i in range(3):
        try:
            r = requests.get(url, headers=UA, timeout=30, **kw)
            r.raise_for_status()
            return r
        except Exception:
            if i == 2:
                raise
            time.sleep(3)


# ------------------------------------------------------------------ SKOR
def skor():
    ev = get(f"{SKOR}/events/ipl").json()
    eid = ev["id"]
    games = get(f"{SKOR}/games", params={"event_id": eid}).json()
    matches, off = [], 0
    while True:
        page = get(f"{SKOR}/matches", params={"event_id": eid, "limit": 100, "offset": off}).json()
        matches += page
        if len(page) < 100:
            break
        off += 100
    boards = {}
    for g in games:
        cat = "women" if "WOMEN" in g["name"].upper() else "men"
        # klasemen resmi "Squad Battle" SKOR (sama dengan tabel di event.skorapp.id/games/<id>/squad-battle)
        rows = get(f"{SKOR}/games/{g['id']}/squad-battle-leaderboard").json()
        boards[cat] = [{"team": team_of(r["squad_name"]), "played": r["battle_total"], "win": r["battle_win"],
                        "lose": r["battle_lose"], "tie": r.get("battle_tie", 0), "points": r["battle_points"],
                        "mdiff": r["match_win"] - r["match_lose"], "sdiff": r["match_score_diff"]} for r in rows]
    return matches, boards


def build_fixtures(matches):
    fx = {}
    for m in matches:
        cat = "women" if "WOMEN" in (m.get("game_name") or "").upper() else "men"
        home = team_of(m["team_a_participants"][0]["name"]) if m.get("team_a_participants") else "?"
        away = team_of(m["team_b_participants"][0]["name"]) if m.get("team_b_participants") else "?"
        f = fx.setdefault(m["round_number"], {"round": m["round_number"], "home": home, "away": away, "rubbers": []})
        sets = [[s["team_a"]["score"], s["team_b"]["score"]] for s in (m.get("sets") or [])]
        f["rubbers"].append({
            "cat": cat, "court": "Putri" if cat == "women" else (m.get("court_name") or "").replace("Tie ", "Putra "),
            "a": [p["name"] for p in (m.get("team_a_lineup") or [])],
            "b": [p["name"] for p in (m.get("team_b_lineup") or [])],
            "sets": sets, "sa": m.get("team_a_score") or 0, "sb": m.get("team_b_score") or 0,
            "done": m.get("status") == "finished",
        })
    out = []
    for f in fx.values():
        f["rubbers"].sort(key=lambda r: (r["cat"] == "women", r["court"]))
        done = [r for r in f["rubbers"] if r["done"]]
        f["done"] = len(done) == len(f["rubbers"]) and len(done) > 0
        f["pa"] = sum(1 for r in done if r["sa"] > r["sb"])
        f["pb"] = sum(1 for r in done if r["sb"] > r["sa"])
        out.append(f)
    return sorted(out, key=lambda f: f["round"])


def build_players(fixtures):
    P = {}
    for f in fixtures:
        for r in f["rubbers"]:
            if not r["done"]:
                continue
            for side, team, won in (("a", f["home"], r["sa"] > r["sb"]), ("b", f["away"], r["sb"] > r["sa"])):
                gw = sum(s[0] if side == "a" else s[1] for s in r["sets"])
                gl = sum(s[1] if side == "a" else s[0] for s in r["sets"])
                sw, sl = (r["sa"], r["sb"]) if side == "a" else (r["sb"], r["sa"])
                for name in r[side]:
                    p = P.setdefault((name, team), {"name": name, "team": team, "cat": r["cat"], "m": 0, "w": 0,
                                                    "sw": 0, "sl": 0, "gw": 0, "gl": 0})
                    p["m"] += 1; p["w"] += int(won); p["sw"] += sw; p["sl"] += sl; p["gw"] += gw; p["gl"] += gl
    return sorted(P.values(), key=lambda p: (-p["w"], -(p["gw"] - p["gl"])))


# ------------------------------------------------------------------ jadwal situs resmi
def text_lines(h):
    t = re.sub(r"<(script|style)[^>]*>.*?</\1>", "", h, flags=re.S)
    t = htmlmod.unescape(re.sub(r"<[^>]+>", "\n", t))
    return [l.strip() for l in t.split("\n") if l.strip()]


def parse_week(lines):
    rows = []
    for i, l in enumerate(lines):
        m = re.fullmatch(r"W(\d+)\.(\d+)\.(\d+)", l)
        if not m:
            continue
        seg = lines[i + 1:i + 25]
        try:
            j = seg.index(")")
            vs = next(k for k in range(j, len(seg)) if seg[k].lower() == "vs")
        except (ValueError, StopIteration):
            continue
        time_txt = "".join(seg[2:j]).replace("(", " ").replace("-", " - ").strip()
        venue = seg[vs + 2] if vs + 2 < len(seg) else ""
        city = seg[vs + 4] if vs + 4 < len(seg) and seg[vs + 3] == "," else ""
        rows.append({"code": l, "week": int(m.group(1)), "date": seg[0], "time": re.sub(r"\s+", " ", time_txt.split("Waktu")[0]).strip(),
                     "home": team_of(seg[vs - 1]), "away": team_of(seg[vs + 1]), "venue": venue, "city": city})
    return rows


def jadwal(max_week=25):
    rows, seen = [], set()
    for w in range(1, max_week + 1):
        try:
            lines = text_lines(get(JADWAL, params={"week": w}).text)
        except Exception:
            continue
        for r in parse_week(lines):
            if r["code"] not in seen:
                seen.add(r["code"]); rows.append(r)
    return sorted(rows, key=lambda r: [int(x) for x in r["code"][1:].split(".")])


# ------------------------------------------------------------------ gabungan
def collect_league():
    out = {"ok": {}}
    try:
        matches, boards = skor()
        fixtures = build_fixtures(matches)
        out.update(fixtures=fixtures, standings=boards, players=build_players(fixtures))
        out["ok"]["skor"] = True
        print(f"SKOR: {len(matches)} partai, {len(fixtures)} laga, {sum(f['done'] for f in fixtures)} selesai")
    except Exception as ex:
        out["ok"]["skor"] = False
        print("SKOR gagal:", ex)
    try:
        sch = jadwal()
        out["schedule"] = sch
        out["ok"]["jadwal"] = bool(sch)
        print(f"Jadwal situs IPL: {len(sch)} laga, pekan {sorted({r['week'] for r in sch})}")
    except Exception as ex:
        out["ok"]["jadwal"] = False
        print("Jadwal gagal:", ex)
    return out


if __name__ == "__main__":
    import json
    print(json.dumps(collect_league(), ensure_ascii=False)[:2000])
