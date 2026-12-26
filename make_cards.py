"""Make 4:5 buy / sell cards with a random player image for each.

Images live in players/<sport>/buy and /sell, or <sport>/buy and /sell.
"""
import base64
import html
import io
import random
from pathlib import Path
import os

from PIL import Image
from playwright.sync_api import sync_playwright

import make_graphics as g

FONTS = ("@import url('https://fonts.googleapis.com/css2?"
         "family=Barlow+Condensed:ital,wght@1,900&family=Inter:wght@700&display=swap');")

CSS = """
*{margin:0;padding:0;box-sizing:border-box}
body{width:1080px;height:1350px;overflow:hidden;position:relative;color:#fff;
 font-family:Inter,Arial,sans-serif;font-weight:700;
 background:radial-gradient(ellipse 560px 520px at 50% 38%,rgba(var(--g),.55),rgba(var(--d),.22) 55%,transparent 75%),#080A10}
div,img{position:absolute}
.player{left:90px;top:90px;width:900px;height:980px;object-fit:contain;object-position:center top;
 filter:drop-shadow(0 0 3px rgba(var(--e),.85)) drop-shadow(0 0 28px rgba(var(--g),.55))}
.fade{left:0;right:0;bottom:0;height:700px;background:linear-gradient(transparent,rgba(8,10,16,.9) 38%,#080A10 56%)}
.logo{left:90px;top:72px;width:250px;height:124px;object-fit:contain;object-position:left top}
.bar{left:90px;top:228px;width:120px;height:10px;background:var(--a)}
.pill{right:90px;top:123px;border:3px solid var(--a);border-radius:99px;padding:14px 32px;font-size:32px;background:rgba(8,10,16,.6)}
.t{left:0;right:0;text-align:center;white-space:nowrap;line-height:1}
.big{font-family:'Barlow Condensed',Impact,sans-serif;font-style:italic;font-weight:900;text-transform:uppercase}
.call{top:689px;font-size:220px;line-height:.95}
.name{top:887px}
.price{top:1006px;font-size:128px;color:#E8B23D}
.why{top:1161px;font-size:32px;color:#D5D8E2}
.why::before,.why::after{content:"";display:inline-block;width:56px;height:4px;background:var(--a);margin:0 22px;vertical-align:middle}
.foot{left:0;right:0;bottom:52px;display:flex;justify-content:center;align-items:baseline;font-size:30px;white-space:nowrap}
.foot img{position:static;width:308px;margin:0 2px 0 11px}
"""


# Background glow, its darker outer ring, and the bright player edge (r,g,b)
GLOW = {
    "bithoops": ("218,135,76", "120,55,20", "255,150,70"),
    "bitfutbol": ("59,178,115", "20,100,60", "80,230,150"),
    "bitfooty": ("218,51,106", "120,20,55", "255,70,135"),
}


def pick_images(sport, action, count):
    """Random images, never the same one twice."""
    folder = Path("players") / sport / action
    if not folder.is_dir():                    # or uploaded without the players folder
        folder = Path(sport) / action
    images = sorted(folder.glob("*.png"))
    if len(images) < count:
        raise SystemExit(f"Need {count} images in {folder}, found {len(images)}")
    return random.sample(images, count)


def data_uri(path):
    image = Image.open(path).convert("RGBA")
    # Clear any faint haze left over from cutting out the background
    alpha = image.getchannel("A").point(lambda v: 0 if v < 40 else v)
    image.putalpha(alpha)
    image = image.crop(alpha.getbbox())
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()


def card_html(sport, action, card, image, date_label):
    e = html.escape
    colour = "#2FD17C" if action == "buy" else "#E5534B"
    size = min(118, int(1500 / max(len(card["name"]), 1) * 1.02))
    glow, deep, edge = GLOW[sport]
    return f"""<!doctype html><meta charset="utf-8"><style>{FONTS}{CSS}:root{{--a:{g.BRANDS[sport][1]};--g:{glow};--d:{deep};--e:{edge}}}</style>
<img class="player" src="{data_uri(image)}"><div class="fade"></div>
<img class="logo" src="data:image/png;base64,{g.LOGOS[sport]}"><div class="bar"></div><div class="pill">{e(date_label)}</div>
<div class="t big call" style="color:{colour}">{action}</div>
<div class="t big name" style="font-size:{size}px">{e(card["name"])}</div>
<div class="t big price">{e(card["price"])}</div>
<div class="t why">{e(card["reason"])}</div>
<div class="foot">Play free at<img src="data:image/png;base64,{g.FANDOM_LOGO}">.com</div>"""


def make_cards(sport, action, cards, date_label):
    """cards is a list of {name, price, reason}. Returns the files made."""
    files = []
    images = pick_images(sport, action, len(cards))
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1080, "height": 1350})
        for number, (card, image) in enumerate(zip(cards, images), 1):
            page.set_content(card_html(sport, action, card, image, date_label), wait_until="networkidle")
            page.evaluate("document.fonts.ready")
            files.append(f"{sport}_{action}_{number}.jpg")
            page.screenshot(path=files[-1], type="jpeg", quality=95)
        browser.close()
    return files


def value(card):
    return float(card["price"].lstrip("$").replace(",", ""))


def running_order(buys, sells):
    """[(action, card)] alternating, starting with the side that holds the dearest player."""
    sides = [("buy", buys), ("sell", sells)]
    if value(sells[0]) > value(buys[0]):
        sides.reverse()
    return [(action, cards[i]) for i in range(len(buys)) for action, cards in sides]


def make_carousel(sport, buys, sells, date_label):
    """Alternating buy and sell slides, dearest player first, then the call to action.

    buys and sells must each be sorted with the most expensive first.
    """
    if len(buys) != 3 or len(sells) != 3:
        raise SystemExit("A carousel needs exactly 3 buys and 3 sells")
    made = {"buy": iter(make_cards(sport, "buy", buys, date_label)),
            "sell": iter(make_cards(sport, "sell", sells, date_label))}
    order = running_order(buys, sells)
    files = []
    for number, (action, _) in enumerate(order, 1):
        files.append(f"{sport}_slide{number}_{action}.jpg")
        os.replace(next(made[action]), files[-1])
    import make_cta
    holdings = [card for _, card in order]
    files.append(make_cta.make_cta(sport, holdings, f"{sport}_slide7_cta.jpg"))
    return files
