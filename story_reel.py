"""The story Reel: a fun fact that opens a chain of questions, then the share price, the name and a buy or sell call.

It takes turns with the mystery player Reel (see reels.py). The stories are in story_reels.json:
add one there to add a player. Every number on screen comes from the site on the day.

    hook > three answer-and-question beats > share price > name, last game and form > call > buttons
"""
import json
import math
import random
import subprocess
import sys
import wave
from datetime import date
from pathlib import Path

import numpy as np

import story_page

ROOT = Path(__file__).resolve().parent
STORIES = ROOT / "story_reels.json"
LOGO = ROOT / "bithoops_long.png"
SR, FPS = 24000, 30
GREEN, RED, GOLD = "#30D158", "#FF453A", "#E8B23D"
GAP = 0.05          # how far the price must sit from the season average before calling buy or sell
MOVE = 3.0          # the latest price move (%) has to be big enough to be worth saying


def stories():
    return json.loads(STORIES.read_text(encoding="utf-8"))


def markup(text):
    """{y:gold words} {r:red words} {g:green words}"""
    for key, colour in (("y", GOLD), ("r", RED), ("g", GREEN)):
        parts = text.split("{%s:" % key)
        text = parts[0] + "".join(f"<span style='color:{colour}'>" + p.replace("}", "</span>", 1) for p in parts[1:])
    return text


# ---------- what the numbers say ----------

def slope(values):
    """The straight-line trend through the last five games."""
    n = len(values)
    mid = (n - 1) / 2
    return sum((i - mid) * v for i, v in enumerate(values)) / sum((i - mid) ** 2 for i in range(n))


def call_for(price, avg, trend):
    """BUY, SELL, or None when it isn't clear (no holds in this format)."""
    gap = price / avg - 1
    if gap >= GAP:
        return "SELL"                                   # too dear, whatever the form
    if gap <= -GAP and trend > 0:
        return "BUY"                                    # cheap and getting better
    return None


def detail(p, history, stats):
    """Everything the video shows about today's player, or None if it isn't a clear enough story."""
    if len(history) < 5 or not stats:
        return None
    last5 = history[-5:]
    values = [float(h["value"]) for h in last5]
    perf = [float(h["performance_value"]) for h in last5]
    change = float(history[-1]["pct_change"] or 0)
    price, avg = p["price"], p["avg"]
    if abs(change) < MOVE or abs(values[-1] - price) > 0.05 * price or avg <= 0:
        return None
    values[-1] = price                                   # the live price is the one quoted everywhere
    verdict = call_for(price, avg, slope(perf))
    if not verdict:
        return None
    game = stats[-1]
    match = game["matches"]
    home = game["team_id"] == match["home_team_id"]
    opponent = match["teams_away" if home else "teams_home"]["name"]
    opponent = "Trail Blazers" if opponent.endswith("Trail Blazers") else opponent.split()[-1]
    number = lambda *keys: int(sum(float(game.get(k) or 0) for k in keys))
    found = [(number("pts"), "PTS", "point"), (number("orb", "drb"), "REB", "rebound"), (number("ast"), "AST", "assist"),
             (number("stl"), "STL", "steal"), (number("blk"), "BLK", "block")]
    line = found[:1] + sorted([f for f in found[1:] if f[0]], key=lambda f: -f[0])[:3]
    day = lambda h: f"{date.fromisoformat(h['match_date'][:10]):%-d %b}".upper()
    return {"verdict": verdict, "price": price, "avg": avg, "change": change, "dates": [day(h) for h in last5],
            "values": values, "perf": perf, "trend": slope(perf), "opponent": opponent, "stats": line}


# ---------- the words ----------

def retold(story):
    """Every second telling of a story opens differently and moves differently."""
    again = story.get("told", 0) % 2 == 1
    return {**story, **(story.get("again", {}) if again else {}), "alt": again}


# the fixed lines: the first telling, then the second
PRICE = ("Because on Bit Hoops, he has a share price.", "And on Bit Hoops, you can own a piece of him.")
GUESS = ("Have you figured out who we're talking about?", "Think you know who he is?")
EXPERTS = ("So what do our Bit Hoops experts say?", "Here's the call from our Bit Hoops experts.")
THIRD = {"So why would anyone ever sell a player that good?": "So who on earth would sell him?",
         "So why would anyone ever sell a player like that?": "So who on earth would sell him?",
         "So is he worth buying, or is it time to sell?": "So would you back him, or get out now?"}


def spoken(story, d, words):
    """Every line the narrator says, keyed by the moment it belongs to. The order is the order in the video."""
    gap = round(abs(d["price"] / d["avg"] - 1) * 100)
    up, sell, move = d["trend"] > 0, d["verdict"] == "SELL", round(abs(d["change"]))
    tally = [f"{words(n)} {name}{'' if n == 1 else 's'}" for n, _, name in d["stats"]]
    tally = tally[0] if len(tally) == 1 else ", ".join(tally[:-1]) + " and " + tally[-1]
    if not sell:
        why = (f"Good form, and he's undervalued. The price is {words(gap)} percent below his season average, "
               "so get in while he's cheap.")
    elif up:
        why = (f"Great form, but he's overvalued. The price is {words(gap)} percent above his season average, "
               "so take the profit.")
    else:
        why = (f"His form is dropping, and he's overvalued. The price is still {words(gap)} percent above "
               "his season average, so get out now.")
    alt = int(story.get("alt", False))
    lines = {"hook": story["hook"]}
    for i, beat in enumerate(story["beats"], 1):
        lines[f"a{i}"], lines[f"q{i}"] = beat["say"], beat["ask"]
    lines.update({
        "a4": f"{PRICE[alt]} {'It' if alt else 'And it'} just {'jumped' if d['change'] > 0 else 'dropped'} "
              f"{words(move)} percent.",
        "q4": GUESS[alt],
        "who": f"It's {story['say']}.",
        "s1": f"Last game against the {d['opponent']}, he had {tally}.",
        "s2": f"And look at his form over five games. It's heading {'up' if up else 'down'}.",
        "e1": EXPERTS[alt],
        "e3": "It's time to sell." if sell else "Now is the time to buy.",
        "e2": why,
        "q5": "Would you sell his shares, or buy more?" if sell else "Would you buy in, or sell what you've got?",
        "c1": "Play free at Bit Hoops dot com.",
    })
    return lines


REUSE = ["So why would anyone ever sell a player that good?", "So is he worth buying, or is it time to sell?", "So why would anyone ever sell a player like that?",
         "Have you figured out who we're talking about?", "So what do our Bit Hoops experts say?",
         "It's time to sell.", "Now is the time to buy.", "Would you sell his shares, or buy more?",
         "Would you buy in, or sell what you've got?", "Play free at Bit Hoops dot com.",
         *PRICE, *GUESS[1:], *EXPERTS[1:], *sorted(set(THIRD.values()))]


def caption(story, d):
    story = retold(story)
    move = "jumped" if d["change"] > 0 else "dropped"
    return (f"{story['hook']}\n\nHis share price on BitHoops just {move} {abs(d['change']):.0f}%. "
            "Have you figured out who he is?\n\nBuy or sell? Drop your call below \U0001F447\n\n"
            "Play free at bithoops.com. No real money required.")


# ---------- the voice ----------

def narrate(story, lines):
    """ElevenLabs where it is switched on, otherwise the built-in voice."""
    import eleven
    import reel_video
    eleven.SAY_AS.update(story.get("say_eleven", {}))
    reel_video.SAY.update({"Dybantsa": "dɪbˈɑːntsə", "Olajuwon": "oʊlˈɑːʒuwɑːn", "Queta": "kˈeɪtə", **story.get("say_kokoro", {})})
    return reel_video.narrate({"sport": "bithoops", "lines": lines, "name": story["player"], "reuse": REUSE})


def word_at(audio, buy):
    """When the call word starts inside "It's time to sell." / "Now is the time to buy.", in seconds."""
    n = int(SR * 0.01)
    e = np.array([np.abs(audio[i:i + n]).max() for i in range(0, len(audio) - n, n)])
    loud = np.where(e > 0.02 * e.max())[0]
    e = e[: loud[-1] + 1]                                    # ignore the silence after the last word
    if buy:                                                   # the closed-lips dip before the "b"
        lo, hi = int(len(e) * 0.55), int(len(e) * 0.85)
        return (lo + int(np.argmin(e[lo:hi])) + 3) * 0.01
    hiss = [np.mean(np.abs(np.diff(np.signbit(audio[i * n:(i + 1) * n]).astype(int)))) > 0.22 and e[i] > 0.02 * e.max()
            for i in range(len(e))]
    starts = [i for i in range(len(e) - 5) if all(hiss[i:i + 5]) and not hiss[i - 1] and len(e) * 0.45 < i]
    return (starts[-1] if starts else int(len(e) * 0.6)) * 0.01


SCENES = (["a0"], ["a1", "q1"], ["a2", "q2"], ["a3", "q3"], ["a4", "q4"], ["a5", "s1", "s2"], ["e1", "e3", "e2"], ["q5", "c1"])
RENAME = {"hook": "a0", "who": "a5"}


def timeline(seconds):
    at, cuts, t = {}, [], 0.05
    for scene in SCENES:
        cuts.append(round(max(t - 0.05, 0), 2))
        for key in scene:
            at[key] = round(t, 2)
            t += seconds[key] + (0.2 if key[0] == "a" and len(scene) > 1 else 0.3)
    return at, cuts, round(t + 1.6, 2)


# ---------- the picture ----------

def uri(data, kind="image/png"):
    import base64
    return f"data:{kind};base64," + base64.b64encode(data).decode()


def silhouette(verdict):
    """A filler player cut-out in one flat colour, so it gives nothing away."""
    import io
    from PIL import Image
    side = "Sell" if verdict == "SELL" else "Buy"
    path = random.choice(sorted((ROOT / "bithoops" / side.lower()).glob("*.png")))
    image = Image.open(path).convert("RGBA")
    alpha = image.getchannel("A").point(lambda v: 0 if v < 40 else v)
    image.putalpha(alpha)
    image = image.crop(alpha.getbbox())
    out = {}
    for name, rgb in (("dark", (0, 0, 0)), ("gold", (232, 178, 61))):
        flat = Image.new("RGBA", image.size, rgb + (255,))
        flat.putalpha(image.getchannel("A"))
        buffer = io.BytesIO()
        flat.save(buffer, "PNG")
        out[name] = uri(buffer.getvalue())
    return out


def fonts():
    css = ""
    for package, name, family, weight, style in (("barlow-condensed", "barlow-condensed-latin-800-italic", "BC", 800, "italic"),
                                                 ("inter", "inter-latin-700-normal", "IN", 700, "normal")):
        path = Path("node_modules/@fontsource") / package / "files" / f"{name}.woff2"
        css += (f"@font-face{{font-family:'{family}';font-weight:{weight};font-style:{style};"
                f"src:url({uri(path.read_bytes(), 'font/woff2')})}}")
    return css


def box(top, inner, extra="", style="", fit=0):
    fit = f"data-fit='{fit}' " if fit else ""
    return f'<div class="a" {fit}{extra} style="top:{top}px;{style}">{inner}</div>'


def holder(top, inner, extra=""):
    return f'<div class="art" style="top:{top}px;{extra}">{inner}</div>'


HOOP = '''<svg width="900" height="600" viewBox="0 0 900 600" style="overflow:visible"><g id="rim"><rect x="250" y="20" width="400" height="270" rx="26" fill="#1D4ED8" stroke="#fff" stroke-width="12"/><rect x="370" y="110" width="160" height="120" fill="none" stroke="#fff" stroke-width="10"/><g id="net"><path d="M355 265 L395 420 L505 420 L545 265 M395 265 L475 420 M450 265 L410 420 M505 265 L425 420 M450 265 L490 420" fill="none" stroke="#fff" stroke-width="7"/></g><ellipse cx="450" cy="262" rx="110" ry="24" fill="none" stroke="#FF3B30" stroke-width="18"/></g>
<g id="ball"><circle r="62" fill="#FF7A1A" stroke="#111" stroke-width="7"/><path d="M-62 0 H62 M0 -62 V62 M-45 -43 Q-6 0 -45 43 M45 -43 Q6 0 45 43" fill="none" stroke="#111" stroke-width="6"/></g><text id="swish" x="450" y="500" fill="#FFD60A" font-size="100" text-anchor="middle">SWISH!</text></svg>'''


def car():
    wheel = lambda x: (f'<g transform="translate({x} 300)"><circle r="56" fill="#0B0D14" stroke="#fff" stroke-width="14"/><g class="spk">'
                       '<path d="M-44 0 H44 M0 -44 V44 M-31 -31 L31 31 M-31 31 L31 -31" stroke="#fff" stroke-width="7"/></g></g>')
    svg = ('<svg width="1080" height="560" viewBox="0 0 1080 560" style="overflow:visible"><g id="posts"></g><g id="body"><path d="M250 295 V235 Q255 210 290 205 L370 195 L450 125 H630 L720 195 L810 210 Q845 217 845 250 V295 Z" fill="#E8B23D"/><path d="M465 145 H535 V195 H400 Z M560 145 H620 L680 195 H560 Z" fill="#0B0D14"/><circle cx="830" cy="245" r="15" fill="#fff"/></g>'
           + wheel(380) + wheel(720) + '<path d="M-40 368 H1120" stroke="#fff" stroke-width="10" stroke-dasharray="70 46" id="road"/><rect x="330" y="400" width="420" height="150" rx="26" fill="#141724" stroke="#E8B23D" stroke-width="6"/><text id="clock" x="540" y="510" fill="#fff" font-size="116" text-anchor="middle">0:00</text><g id="streak" stroke="#ffffff88" stroke-width="8" stroke-linecap="round"><path d="M80 190 h130 M30 245 h170 M110 300 h90"/></g></svg>')
    days = "".join(f"<b>{d}</b>" for d in "MON TUE WED THU FRI SAT SUN".split())
    return holder(640, svg) + f'<div id="days">{days}</div>'


# the glow, spinning rays and shockwaves behind a story picture
FLARE = '<i class="halo"></i><i class="rays"></i><i class="wave"></i><i class="wave"></i><i class="wave"></i>'


def scene_art(spec):
    kind = spec["type"]
    if kind == "hoop":
        return holder(600, HOOP)
    if kind == "car":
        return car()
    if kind == "icons":
        around = "".join(f'<span class="eorb">{e}</span>' for e in spec["around"])
        stamp = f'<span class="stamp">{spec["stamp"]}</span>' if spec.get("stamp") else ""
        return holder(640, f'<div class="ic">{FLARE}<span class="emain">{spec["main"]}</span>{around}{stamp}</div>')
    if kind == "versus":
        card = lambda side, part: f'<div class="card {side}"><b>{part[0]}</b><small>{part[1]}</small></div>'
        return holder(640, f'<div class="vs">{FLARE}{card("l", spec["left"])}{card("r", spec["right"])}<em>VS</em></div>')
    if kind == "score":
        side = lambda cls, part: f'<div class="side {cls}"><small>{part[0]}</small><b data-n="{part[1]}">0</b></div>'
        return holder(640, f'<div class="score">{FLARE}<div class="board">{side("l", spec["left"])}{side("r", spec["right"])}</div><em>1 POINT!</em></div>')
    if kind == "number":
        label = f'<div class="numlab">{spec["label"]}</div>' if spec.get("label") else ""
        return holder(620, f'<div class="numbox">{FLARE}<div class="num"></div>{label}</div>')
    if kind == "trip":
        end = lambda x, part: (f'<text class="end" x="{x}" y="380" font-size="140" text-anchor="middle">{part[0]}</text>'
                               f'<text x="{x}" y="470" fill="#fff" font-size="56" text-anchor="middle">{part[1]}</text>')
        return holder(640, '<svg width="1080" height="580" viewBox="0 0 1080 580" style="overflow:visible">'
                      f'<path class="trail" d="M170 300 Q540 -200 910 300" fill="none" stroke="{GOLD}" stroke-width="10" stroke-dasharray="26 22"/>'
                      + end(170, spec["from"]) + end(910, spec["to"])
                      + f'<text class="mover" font-size="110" text-anchor="middle">{spec["by"]}</text>'
                      f'<rect x="340" y="480" width="400" height="90" rx="45" fill="#141724" stroke="{GOLD}" stroke-width="6"/>'
                      f'<text x="540" y="545" fill="#fff" font-size="60" text-anchor="middle">{spec["label"]}</text></svg>')
    raise ValueError(f"Unknown animation: {kind}")


def price_chart(d, colour):
    values = d["values"]
    lo, hi = min(values), max(values)
    pad = (hi - lo) * 0.2 or 1
    x = lambda i: 90 + i * 215
    y = lambda v: 390 - (v - lo) / ((hi - lo) or 1) * 300
    svg = '<svg width="1040" height="490" viewBox="0 0 1040 490" style="overflow:visible">'
    svg += "".join(f'<line x1="40" x2="1000" y1="{h}" y2="{h}" stroke="#ffffff22" stroke-width="3"/>' for h in (90, 190, 290, 390))
    svg += (f'<polygon id="area" fill="{colour}33"/><polyline id="line" fill="none" stroke="{colour}" stroke-width="15" '
            'stroke-linejoin="round" stroke-linecap="round"/>')
    for i, (v, day) in enumerate(zip(values, d["dates"])):
        low = i and v < values[i - 1]
        label = ""
        if i < 4:                                              # today's price is the big one on the left
            ty = y(v) + 70 if low and y(v) <= 320 else y(v) - 34
            label = f'<text x="{x(i)}" y="{ty}" fill="#fff" font-size="50" text-anchor="middle">${v:.2f}</text>'
        svg += (f'<g class="pt"><circle cx="{x(i)}" cy="{y(v)}" r="16" fill="{colour}" stroke="#080A10" stroke-width="6"/>{label}</g>'
                f'<text x="{x(i)}" y="480" fill="#B9BECE" font-size="34" text-anchor="middle">{day}</text>')
    svg += '<circle id="ring" r="30" fill="none" stroke="#fff" stroke-width="6"/><circle id="rider" r="20" fill="#fff"/></svg>'
    return svg, [[x(i), y(v), v] for i, v in enumerate(values)]


def form_bars(d):
    perf, avg = d["perf"], d["avg"]
    scale = 345 / max(max(perf), avg, 1)
    y = lambda v: min(max(420 - v * scale, 30), 420)
    svg = '<svg width="960" height="480" viewBox="0 0 960 480" style="overflow:visible">'
    for i, (day, v) in enumerate(zip(d["dates"], perf)):
        left = 20 + i * 192
        svg += (f'<rect class="br" data-h="{max(v, 0) * scale}" x="{left}" width="150" rx="12" fill="{GREEN if v > avg else RED}" opacity=".75"/>'
                f'<text class="bv" data-v="{v}" x="{left + 75}" y="396" fill="#fff" font-size="46" text-anchor="middle"></text>'
                f'<text x="{left + 75}" y="466" fill="#B9BECE" font-size="36" text-anchor="middle">{day}</text>')
    svg += f'<line x1="0" x2="960" y1="{y(avg)}" y2="{y(avg)}" stroke="#fff" stroke-width="4" stroke-dasharray="16 14" opacity=".7" id="avg"/>'
    svg += ('<defs><marker id="head" viewBox="0 0 10 10" refX="5" refY="5" markerWidth="4" markerHeight="4" orient="auto">'
            '<path d="M0 0L10 5L0 10z" fill="#FFD60A"/></marker></defs><line id="trend" x1="95" stroke="#FFD60A" stroke-width="20" stroke-linecap="round"/></svg>')
    mean = sum(perf) / len(perf)
    return svg, y(mean - 2 * d["trend"]), y(mean + 2 * d["trend"])


def page(story, d, ticker, at, seconds, cuts, end, call_time):
    up, buy = d["change"] > 0, d["verdict"] == "BUY"
    move = GREEN if up else RED
    main, other = (GREEN, RED) if buy else (RED, GREEN)
    gap = abs(d["price"] / d["avg"] - 1) * 100
    good = d["trend"] > 0
    if buy:
        why = ("GOOD FORM, AND UNDERVALUED", f"PRICE ${d['price']:.2f} IS {gap:.0f}% BELOW HIS ${d['avg']:.2f} SEASON AVERAGE. GET IN WHILE HE'S CHEAP.")
        risk = ("THE RISK", "ONE QUIET GAME AND HIS PRICE CAN FALL.")
    elif good:
        why = ("GOOD FORM, BUT OVERVALUED", f"PRICE ${d['price']:.2f} IS {gap:.0f}% ABOVE HIS ${d['avg']:.2f} SEASON AVERAGE. TAKE THE PROFIT.")
        risk = ("WHY YOU MIGHT BUY", "HIS FORM IS STILL HEADING UP.")
    else:
        why = ("FORM DOWN, AND OVERVALUED", f"PRICE ${d['price']:.2f} IS STILL {gap:.0f}% ABOVE HIS ${d['avg']:.2f} SEASON AVERAGE. GET OUT NOW.")
        risk = ("WHY YOU MIGHT HOLD ON", "ONE BIG GAME CAN TURN IT AROUND.")
    cut = silhouette(d["verdict"])
    chart, points = price_chart(d, move)
    bars, y0, y1 = form_bars(d)
    tiles = "".join(f'<div class="tile" data-n="{n}"><b>0</b><small>{label}</small></div>' for n, label, _ in d["stats"])
    orbs = f'<div class="orb">{"⭐" if story.get("alt") else "🏀"}</div>' * 3

    props = "".join(f'<div class="prop">{e}</div>' for e in story.get("props", []))
    tag = f'<div id="tag">{story["tag"]}</div>' if story.get("tag") else ""
    screens = ['<div class="s" id="s0"><i class="beam"></i><i class="beam"></i>' + box(230, markup(story["top"]), 'data-kar="a0"', "font-size:150px", 460)
               + holder(714, f'<div class="sil" id="sil0"><img src="{cut["dark"]}"><div class="qm">?</div></div>') + orbs + props + tag
               + box(1270, markup(story["bottom"]), 'data-kar="a0"', "font-size:110px", 440) + '</div>']
    for i, beat in enumerate(story["beats"], 1):
        screens.append(f'<div class="s" id="s{i}">' + scene_art(beat["art"])
                       + box(230, markup(beat["screen"]), f'data-say="a{i}"', "font-size:108px", 370)
                       + box(1270, beat["ask"].upper(), f'data-say="q{i}" data-lines="3"', f"font-size:100px;color:{GOLD}", 340) + '</div>')
    screens.append('<div class="s" id="s4">'
                   + box(230, (f"ON <span style='color:{GOLD}'>BITHOOPS</span> YOU CAN<br><span style='color:{GREEN}'>OWN A PIECE</span> OF HIM.<br>" if story.get("alt") else
                          f"BECAUSE ON <span style='color:{GOLD}'>BITHOOPS</span><br>HE HAS A <span style='color:{GREEN}'>SHARE PRICE.</span><br>") +
                         f"<span style='font-size:.8em'>{'IT' if story.get('alt') else 'AND IT'} JUST {'JUMPED' if up else 'DROPPED'} <span style='color:{move}'>{abs(d['change']):.0f}%.</span></span>",
                         'data-say="a4"', "font-size:100px", 330)
                   + box(580, "SHARE PRICE: LAST 5 GAMES", "", "font-size:48px;color:#B9BECE")
                   + f'<div id="price">${d["values"][0]:.2f}</div><div id="badge" style="background:{move};color:{"#06210F" if up else "#fff"}">{"▲" if up else "▼"} {abs(d["change"]):.0f}%</div>'
                   + holder(760, chart)
                   + box(1290, "THINK YOU KNOW<br>WHO HE IS?" if story.get("alt") else "HAVE YOU FIGURED OUT<br>WHO WE'RE TALKING ABOUT?", 'data-say="q4"', f"font-size:92px;color:{GOLD}", 320) + '</div>')
    screens.append('<div class="s" id="s5">' + box(230, story["show"], 'data-say="a5"', f"font-size:160px;color:{GOLD}", 200)
                   + box(440, f"LAST GAME v {d['opponent'].upper()}", "", "font-size:66px", 90) + f'<div class="tiles">{tiles}</div>'
                   + box(775, f"FORM: <span style='color:#FFD60A'>{'HEADING UP ↗' if good else 'HEADING DOWN ↘'}</span>", 'id="formt" data-say="s2x"', "font-size:84px")
                   + f'<div class="chart">{bars}</div>' + box(1420, f"- - - SEASON AVERAGE ${d['avg']:.2f}", "", "font-size:40px") + '</div>')
    screens.append('<div class="s" id="s6">' + box(220, f"OUR <span style='color:{GOLD}'>BITHOOPS</span> EXPERTS SAY", 'data-say="e1"', "font-size:86px", 120)
                   + box(350, "NOW IS THE TIME TO" if buy else "IT'S TIME TO", 'id="ittt"', "font-size:104px", 130)
                   + box(480, d["verdict"], 'id="sellw"', f"font-size:380px;color:{main};text-shadow:0 0 50px {main}88")
                   + f'<div class="box" id="w1" style="top:940px;border-color:{main}"><h style="color:{main}">{why[0]}</h>{why[1]}</div>'
                   + f'<div class="box" id="w2" style="top:1270px;border-color:{other}"><h style="color:{other}">{risk[0]}</h>{risk[1]}</div></div>')
    screens.append('<div class="s" id="s7">' + holder(268, f'<div class="sil" style="width:480px;height:410px"><img src="{cut["gold"]}"></div>')
                   + box(630, f"SELL <span style='color:{GREEN}'>OR</span> BUY?", 'data-say="q5"', "font-size:170px", 210)
                   + f'<div id="bsell" class="btn" style="left:90px;background:{RED}">SELL</div><div id="bbuy" class="btn" style="left:570px;background:{GREEN}">BUY</div><div id="tap">👆</div>'
                   + box(1080, "COMMENT YOUR CALL 👇", "", f"font-size:80px;color:{GOLD}")
                   + f'<div id="cta"><div style="font-size:76px;color:{GOLD}">PLAY FREE AT</div><div class="url"><img src="{uri(LOGO.read_bytes())}"><span>.com</span></div><i id="shine"></i></div></div>')

    tick = "".join(f'<span>{n} ${v:.2f} <i style="color:{GREEN if c > 0 else RED}">{"▲" if c > 0 else "▼"}{abs(c):.1f}%</i></span>' for n, v, c in ticker)
    rgb = lambda good_: "48,209,88" if good_ else "255,59,48"
    consts = dict(SC=cuts, AT=at, L=seconds, SELL=call_time, END=end, PTS=points, Y0=y0, Y1=y1, UP=up, FORMUP=good,
                  BUY=buy, ALT=bool(story.get("alt")), MOVE=move, VC=main, MC=rgb(up), VCR=rgb(buy), ARTS=[b["art"] for b in story["beats"]])
    return ('<meta charset="utf-8"><style>' + fonts() + story_page.CSS + '</style><canvas id="bg" width="1080" height="1920"></canvas><div id="stage">'
            + "".join(screens) + '</div>' + f'<div id="tick"><div>{tick}{tick}</div></div><div id="prog"></div>'
            '<div id="fine">In-game currency only · No real money required · Prices can fall</div><canvas id="fx" width="1080" height="1920"></canvas>'
            + "<script>" + "".join(f"const {k}={json.dumps(v)};" for k, v in consts.items()) + story_page.JS + "</script>")


# ---------- the sound ----------

def soundtrack(voice, at, seconds, cuts, end, call_time, d, story, path):
    a = np.zeros(int(end * SR) + SR, np.float32)
    rng = np.random.default_rng(3)

    def put(when, sound):
        i = int(when * SR)
        if i < len(a):
            a[i:i + len(sound)] += sound[:len(a) - i].astype(np.float32)

    def tone(f, length, decay, vol):
        x = np.arange(int(length * SR)) / SR
        return vol * np.sin(2 * math.pi * f * x) * np.exp(-x * decay) * np.minimum(x / 0.004, 1)

    def boom():
        x = np.arange(int(0.8 * SR)) / SR
        f = 45 + 90 * np.exp(-x * 14)
        noise = rng.standard_normal(len(x)) * np.exp(-x * 35) * 0.3
        return 0.8 * np.sin(2 * math.pi * np.cumsum(f) / SR) * np.exp(-x * 5) + noise

    def swoosh():                                   # noise through a filter that sweeps up then down
        n = int(0.5 * SR)
        x = np.arange(n) / n
        f = 250 + 2600 * np.sin(np.pi * np.clip(x * 0.9, 0, 1)) ** 2
        g = 2 * np.sin(np.pi * f / SR)
        noise = rng.standard_normal(n)
        low = band = 0.0
        out = np.zeros(n)
        for i in range(n):
            low += g[i] * band
            high = noise[i] - low - 0.45 * band
            band += g[i] * high
            out[i] = band
        out *= np.sin(np.pi * x ** 0.8) ** 2
        return 0.95 * out / np.abs(out).max()

    for i, when in enumerate(cuts):
        put(when, boom())
        if i:
            put(when - 0.3, swoosh())
    for i in range(1, 6):
        put(at[f"q{i}"] - 0.08, tone(990, 0.25, 14, 0.25))
    for i, beat in enumerate(story["beats"], 1):
        if beat["art"]["type"] == "number":          # the count ticking, then a ding
            for j in range(16):
                put(cuts[i] + 1.4 * (j / 16) ** 1.6, tone(1500, 0.05, 60, 0.16))
            put(cuts[i] + 1.4, tone(1046, 0.5, 7, 0.3))
            put(cuts[i] + 1.4, tone(1568, 0.5, 7, 0.22))
    for i in range(24):
        put(at["a4"] + 0.5 + i * 0.115, tone(700 + i * 45 if d["change"] > 0 else 1800 - i * 45, 0.06, 50, 0.14))
    put(at["a4"] + 3.5, tone(1760, 0.4, 9, 0.3))
    for f in (0.34, 0.5, 0.66, 0.82)[:len(d["stats"])]:
        put(at["s1"] + seconds["s1"] * f, tone(880, 0.12, 30, 0.25))
    for i in range(5):
        put(cuts[5] + 0.5 + i * 0.22, tone(420 + i * 70, 0.12, 28, 0.18))
    put(call_time, boom())
    put(call_time, tone(220, 0.5, 6, 0.3))
    t = 0.5
    while t < cuts[5]:                               # a heartbeat under the mystery
        put(t, tone(58, 0.18, 22, 0.45))
        put(t + 0.13, tone(52, 0.16, 24, 0.28))
        t += 0.8
    a *= 0.4
    for key, clip in voice.items():
        put(at[key], clip / max(np.abs(clip).max(), 1e-4) * 0.88)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(a[:int(end * SR)], -1, 1) * 32767).astype("<i2").tobytes())


# ---------- filming ----------

def film(folder, first, last):
    """Film frames first..last-1 of the page in folder into one silent clip."""
    from playwright.sync_api import sync_playwright
    folder = Path(folder)
    job = json.loads((folder / "job.json").read_text())
    out = folder / f"part{first}.mp4"
    with sync_playwright() as p:
        browser = p.chromium.launch()
        view = browser.new_page(viewport={"width": 1080, "height": 1920})
        errors = []
        view.on("pageerror", lambda e: errors.append(str(e)))
        view.set_content((folder / "page.html").read_text(encoding="utf-8"))
        view.evaluate("Promise.all([...document.fonts].map(f=>f.load())).then(()=>Promise.all([...document.images].map(i=>i.decode())))")
        # keep well under 20 MB: the free host that Instagram fetches the video from refuses bigger files
        rate = min(2200, int(17_000_000 * 8 / job["end"] / 1000) - 200)
        encoder = subprocess.Popen(
            ["ffmpeg", "-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", str(FPS), "-i", "-", "-c:v", "libx264",
             "-preset", "veryfast", "-crf", "23", "-maxrate", f"{rate}k", "-bufsize", f"{rate * 2}k", "-pix_fmt", "yuv420p", str(out)],
            stdin=subprocess.PIPE)
        for i in range(first, last):
            view.evaluate(f"render({i / FPS})")
            encoder.stdin.write(view.screenshot(type="jpeg", quality=92))
        encoder.stdin.close()
        if encoder.wait() or errors:
            raise SystemExit(f"The video could not be made {errors[:1]}")
        browser.close()


def make(story, d, ticker, video, cover, voice=None):
    """Build the Reel and its cover. Returns (seconds long, the lines spoken)."""
    import os
    import tempfile
    from playwright.sync_api import sync_playwright
    from reels import words
    story = retold(story)
    if story["alt"]:
        story["beats"] = story["beats"][:2] + [{**story["beats"][2], "ask": THIRD.get(story["beats"][2]["ask"], story["beats"][2]["ask"])}]
    lines = spoken(story, d, words)
    voice = voice or narrate(story, lines)
    voice = {RENAME.get(k, k): v for k, v in voice.items()}
    seconds = {k: len(v) / SR for k, v in voice.items()}
    at, cuts, end = timeline(seconds)
    call_time = round(at["e3"] + word_at(voice["e3"], d["verdict"] == "BUY"), 2)
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        html = page(story, d, ticker, at, seconds, cuts, end, call_time)
        (folder / "page.html").write_text(html, encoding="utf-8")
        (folder / "job.json").write_text(json.dumps({"end": end}))
        soundtrack(voice, at, seconds, cuts, end, call_time, d, story, folder / "sound.wav")
        frames = int(end * FPS)
        workers = max(1, min(4, os.cpu_count() or 1))
        splits = [frames * i // workers for i in range(workers + 1)]
        jobs = [subprocess.Popen([sys.executable, str(ROOT / "story_reel.py"), str(folder), str(a), str(b)])
                for a, b in zip(splits, splits[1:])]
        if any([j.wait() for j in jobs]):
            raise SystemExit("The video could not be made")
        (folder / "list.txt").write_text("".join(f"file 'part{a}.mp4'\n" for a in splits[:-1]))
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(folder / "list.txt"),
                        "-i", str(folder / "sound.wav"), "-c:v", "copy", "-af", "loudnorm=I=-15:TP=-1.5", "-ar", "48000",
                        "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(video)], check=True)
        with sync_playwright() as p:                       # the cover: the opening screen, fully in place
            browser = p.chromium.launch()
            view = browser.new_page(viewport={"width": 1080, "height": 1920})
            view.set_content(html)
            view.evaluate("Promise.all([...document.fonts].map(f=>f.load())).then(()=>Promise.all([...document.images].map(i=>i.decode())))")
            view.evaluate(f"render({cuts[1] - 0.2})")
            view.screenshot(path=str(cover), type="jpeg", quality=92)
            browser.close()
    return end, lines


if __name__ == "__main__":
    film(sys.argv[1], int(sys.argv[2]), int(sys.argv[3]))
