import sys
from pathlib import Path
sys.path.insert(0, "tools")
import shot
from playwright.sync_api import sync_playwright
page_path = Path("build/preview-countries.html").resolve()
JS = """() => [...document.querySelectorAll('.q-flag img, .s-fig.flag img')].map(i => {
  const r = i.getBoundingClientRect(); const cs = getComputedStyle(i);
  return {src: i.getAttribute('src').split('/').pop(), where: i.closest('.q-flag') ? 'front' : 'back',
          nat: i.naturalWidth / i.naturalHeight, w: r.width, h: r.height, fit: cs.objectFit,
          bw: parseFloat(cs.borderLeftWidth)};
})"""
with sync_playwright() as p:
    b = p.chromium.launch(env=shot.browser_env())
    for name, (w, h) in {"desktop": (1100, 800), "mobile": (390, 800), "tablet": (720, 1000), "small": (320, 560)}.items():
        pg = b.new_page(viewport={"width": w, "height": h}); pg.goto(page_path.as_uri()); pg.wait_for_load_state("load")
        rows = pg.evaluate(JS); bad = []
        for r in rows:
            shown = (r["w"] - 2 * r["bw"]) / (r["h"] - 2 * r["bw"])
            if abs(shown / r["nat"] - 1) > 0.02: bad.append((r["src"], r["where"], round(r["nat"], 3), round(shown, 3), round(r["w"]), round(r["h"])))
        print(name, len(rows), "imgs; mismatches:", len(bad), bad[:12])
    b.close()
