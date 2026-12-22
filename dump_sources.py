"""Buka halaman Skor & situs IPL pakai browser otomatis, simpan teks + respons API mentah ke dumps/."""
import json, re
from pathlib import Path
from playwright.sync_api import sync_playwright

OUT = Path(__file__).resolve().parent / "dumps"
OUT.mkdir(exist_ok=True)
PAGES = {
    "skor_matches": "https://event.skorapp.id/matches?id=ipl",
    "skor_stats": "https://event.skorapp.id/stats?id=ipl",
    "skor_live": "https://event.skorapp.id/live?id=ipl",
    "ipl_jadwal": "https://www.indonesianpadelleague.com/indonesian-padel-league/jadwal",
}

def run():
    with sync_playwright() as p:
        b = p.chromium.launch()
        for name, url in PAGES.items():
            pg = b.new_page(viewport={"width": 1280, "height": 900})
            apis = []
            def on_resp(r):
                ct = r.headers.get("content-type", "")
                if "json" in ct and "_next/static" not in r.url:
                    try:
                        apis.append({"url": r.url, "status": r.status, "body": r.json()})
                    except Exception:
                        pass
            pg.on("response", on_resp)
            try:
                pg.goto(url, wait_until="networkidle", timeout=60000)
                pg.wait_for_timeout(3000)
                last = -1
                for _ in range(40):  # scroll + klik "muat lagi" sampai tidak bertambah
                    pg.mouse.wheel(0, 20000); pg.wait_for_timeout(1200)
                    for txt in ["Load more", "Muat", "Lihat lebih", "Show more", "Selengkapnya"]:
                        btn = pg.get_by_text(re.compile(txt, re.I))
                        if btn.count():
                            try: btn.first.click(timeout=2000); pg.wait_for_timeout(1500)
                            except Exception: pass
                    n = len(pg.inner_text("body"))
                    if n == last: break
                    last = n
                (OUT / f"{name}.txt").write_text(pg.inner_text("body"), encoding="utf-8")
                (OUT / f"{name}.html").write_text(pg.content(), encoding="utf-8")
                print(name, "ok", last, "chars,", len(apis), "json")
            except Exception as ex:
                print(name, "GAGAL", ex)
            (OUT / f"{name}_api.json").write_text(json.dumps(apis, ensure_ascii=False)[:20_000_000], encoding="utf-8")
            pg.close()
        # bundle JS situs IPL (jadwal kemungkinan tertanam di sini)
        pg = b.new_page()
        pg.goto(PAGES["ipl_jadwal"], wait_until="networkidle")
        for src in pg.eval_on_selector_all("script[src]", "els => els.map(e => e.src)"):
            if "/assets/" in src:
                r = pg.request.get(src)
                (OUT / "ipl_bundle.js").write_text(r.text(), encoding="utf-8")
                print("bundle", src, len(r.text()))
        b.close()

if __name__ == "__main__":
    run()
