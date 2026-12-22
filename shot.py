"""Sementara: screenshot dashboard (mobile & desktop) untuk cek tampilan."""
from pathlib import Path
from playwright.sync_api import sync_playwright
OUT = Path("shots"); OUT.mkdir(exist_ok=True)
url = (Path(__file__).resolve().parent / "index.html").as_uri()
with sync_playwright() as p:
    b = p.chromium.launch()
    for name, vp in (("m", {"width": 390, "height": 844}), ("d", {"width": 1280, "height": 900})):
        pg = b.new_page(viewport=vp, device_scale_factor=1)
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(url); pg.wait_for_timeout(2500)
        pg.screenshot(path=OUT / f"{name}_pen.png", full_page=True)
        for t in ("kls", "hsl", "pmn"):
            pg.click(f'#tabs button[data-t="{t}"]'); pg.wait_for_timeout(400)
            if t == "hsl":
                pg.click("#res .fx .row")
            pg.screenshot(path=OUT / f"{name}_{t}.png", full_page=True)
        print(name, errs)
    b.close()
