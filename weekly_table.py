"""The Fandom Table: the 10 most valuable players, posted to the grid once a week.

    python weekly_table.py build      make the image and caption (if due)
    python weekly_table.py summary    show them on the GitHub run page
    python weekly_table.py publish    post them
Set PREVIEW=1 to build whatever the date, without recording or posting anything.
"""
import base64
import html
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from playwright.sync_api import sync_playwright

import post_story
import weekly_picks
import weekly_post
from make_graphics import FANDOM_LOGO, LOGOS
from reel_sports import open_market

# Which sports are in the table, and from when. To add BitFutbol, add this line:
#     "bitfutbol": date(2027, 1, 1),        (use the day you want it to start)
SPORTS = {
    "bithoops": date(2026, 1, 1),
    "bitfooty": date(2027, 3, 1),
}
NAMES = {"bithoops": "BitHoops", "bitfutbol": "BitFutbol", "bitfooty": "BitFooty"}
FIRST = date(2027, 1, 1)              # the first post. Every Friday after that
STATE = Path("table.json")
FONTS = Path(os.environ.get("FONTS", "node_modules/@fontsource"))


def today():
    return datetime.now(ZoneInfo("Australia/Melbourne")).date()


def preview():
    return bool(os.environ.get("PREVIEW"))


def state():
    return json.loads(STATE.read_text()) if STATE.exists() else {"posted": [], "last": None}


def slot(day):
    """The Friday this run belongs to (GitHub can run a day late), or None."""
    friday = day - timedelta(days=(day.weekday() - 4) % 7)
    if friday >= FIRST and (day - friday).days <= 1:
        return friday
    return None


def folder():
    name = today().isoformat() + "-preview" if preview() else slot(today()).isoformat()
    return Path("table") / name


def live_sports():
    return [s for s, start in SPORTS.items() if today() >= start]


def read_players(browser, sport):
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    open_market(page, sport)
    # the table shows grey placeholder rows first: wait for real prices
    page.wait_for_function("/\\$\\d/.test(document.querySelector('table tbody').innerText)", timeout=40000)
    page.wait_for_timeout(3000)
    rows = weekly_picks.read_table(page)
    page.close()
    players = []
    for (name, _), row in rows.items():
        price = weekly_picks.number(row.get("VALUE"))
        if name and price is not None:
            players.append({"sport": sport, "name": name, "price": price,
                            "chg": weekly_picks.number(row.get("CHG%")) or 0.0})
    if len(players) < 100:
        raise SystemExit(f"Only {len(players)} players read from {NAMES[sport]}, so nothing was made")
    print(f"Read {len(players)} players from {NAMES[sport]}")
    return players


def top_ten(players):
    return sorted(players, key=lambda p: (-p["price"], -p["chg"], p["name"]))[:10]


def sports_text(sports):
    names = [NAMES[s] for s in sports]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def face(family, package, weight, style="normal", subset="latin"):
    data = base64.b64encode((FONTS / package / "files" / f"{package}-{subset}-{weight}-{style}.woff2").read_bytes())
    spread = "unicode-range:U+0100-024F;" if subset == "latin-ext" else ""
    return (f"@font-face{{{spread}font-family:{family};font-weight:{weight};font-style:{style};"
            f"src:url(data:font/woff2;base64,{data.decode()})}}")


def page_html(rows, sports, day):
    fonts = face("BC", "barlow-condensed", 900, "italic")
    fonts += "".join(face("IN", "inter", w) + face("IN", "inter", w, subset="latin-ext") for w in (500, 700, 900))
    body = ""
    for i, p in enumerate(rows, 1):
        c = p["chg"]
        move = (f'<i class="up">&#9650; {c:.1f}%</i>' if c > 0 else
                f'<i class="down">&#9660; {-c:.1f}%</i>' if c < 0 else '<i class="same">&#8212;</i>')
        body += (f'<div class="row{" first" if i == 1 else ""}"><b class="rank">{i}</b>'
                 f'<img class="tag" src="data:image/png;base64,{LOGOS[p["sport"]]}">'
                 f'<span class="name">{html.escape(p["name"])}</span><span class="mv">{move}</span>'
                 f'<span class="val">${p["price"]:.2f}</span></div>')
    subtitle = f"Top 10 player values on {sports_text(sports)} &middot; {day.day} {day:%B}"
    return f"""<meta charset=utf-8><style>{fonts}
*{{margin:0;padding:0;box-sizing:border-box}}
body{{width:1080px;height:1350px;background:#0B0D14;color:#F4F5F8;font-family:IN,Inter,Arial,sans-serif;padding:56px 60px;font-variant-numeric:tabular-nums}}
.logo{{width:300px;display:block;margin:0 auto 18px}}
h1{{font:900 italic 104px/1 BC;text-transform:uppercase;text-align:center;white-space:nowrap}} h1 em{{color:#E8B23D}}
p.sub{{text-align:center;color:#8A91A8;font-size:30px;font-weight:700;margin:10px 0 20px;white-space:nowrap}}
.row{{display:flex;align-items:center;gap:22px;height:84px;background:#141724;border:2px solid #252A3B;border-radius:20px;padding:0 30px;margin-bottom:8px}}
.first{{border-color:#E8B23D}}
.head{{display:flex;align-items:center;gap:22px;padding:0 32px;margin-bottom:10px;font-size:21px;font-weight:900;text-transform:uppercase;letter-spacing:1px;color:#8A91A8}}
.head span{{white-space:nowrap}}
.head .rank{{width:46px;font:inherit;color:inherit}} .head .tag{{width:88px;height:auto;text-align:center}}
.head .name{{font:inherit}} .head .mv{{width:130px;font:inherit;display:flex;justify-content:flex-end}}
.head .val{{width:170px;font:inherit;color:inherit;text-align:right}}
.rank{{width:46px;font:900 italic 50px BC;color:#8A91A8}} .first .rank{{color:#E8B23D}}
.tag{{width:88px;height:46px;object-fit:contain}}
.name{{flex:1;min-width:0;font-size:36px;font-weight:700;white-space:nowrap}}
.mv{{width:130px;text-align:right;font-size:27px;font-weight:700}} .mv i{{font-style:normal}}
.up{{color:#3BB273}} .down{{color:#E5534B}} .same{{color:#8A91A8}}
.val{{width:170px;text-align:right;color:#E8B23D;font-size:42px;font-weight:900}}
.foot{{text-align:center;font-size:32px;font-weight:700;margin-top:22px}}
.small{{text-align:center;font-size:21px;color:#8A91A8;margin-top:10px}}</style>
<img class=logo src="data:image/png;base64,{FANDOM_LOGO}">
<h1>The <em>Fandom</em> Table</h1><p class=sub>{subtitle}</p>
<div class=head><span class=rank>#</span><span class=tag>Sport</span><span class=name>Player</span><span class=mv>Last change</span><span class=val>Price</span></div>
{body}
<div class=foot>Who's in your portfolio? Play free at BitFandom.com</div>
<div class=small>In-game currency only. No real money required.</div>"""


CLOSERS = [
    "Who's in your portfolio?",
    "Who would you buy right now?",
    "Which of these would you sell?",
    "Who's missing from this list next week?",
    "Who takes top spot next week?",
    "Holding any of these?",
    "Which price looks too high to you?",
    "Who's your pick to climb?",
]


def caption(rows, sports, day):
    """Names the leader and the biggest climber, and ends differently each week."""
    week = day.isocalendar()[1]
    leader, climber = rows[0], max(rows, key=lambda p: p["chg"])
    lines = [f"The Fandom Table \U0001F4C8 the 10 most valuable players on {sports_text(sports)} this week."]
    facts = f"{leader['name']} leads the table at ${leader['price']:.2f}."
    if climber["chg"] > 0:
        if climber is leader:
            facts += f" He's also the biggest climber, up {climber['chg']:.1f}% last time out."
        else:
            facts += (f" Biggest climber: {climber['name']}, up {climber['chg']:.1f}% "
                      f"to ${climber['price']:.2f}.")
    lines += [facts, f"{CLOSERS[week % len(CLOSERS)]} \U0001F447",
              "Play free at bitfandom.com. No real money required."]
    return "\n\n".join(lines)


def due():
    """Why nothing should be made, or None if a post is due."""
    if slot(today()) is None:
        return f"not a posting day (first post {FIRST:%d %B %Y}, then every Friday)"
    if slot(today()).isoformat() in state()["posted"]:
        return "already posted this week"
    return None


def build():
    weekly_post.output(ready="false")
    if not preview():
        reason = due()
        if reason:
            print(f"{reason}, nothing to do")
            return
        if (folder() / "caption.txt").exists():
            print("this week's table is already made")
            weekly_post.output(ready="true")
            return
    sports = live_sports()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        rows = top_ten([x for s in sports for x in read_players(browser, s)])
        signature = [[r["sport"], r["name"], r["price"]] for r in rows]
        if not preview() and signature == state()["last"]:
            print("the table hasn't changed since the last post (off season?), not posting")
            browser.close()
            return
        out = folder()
        out.mkdir(parents=True, exist_ok=True)
        page = browser.new_page(viewport={"width": 1080, "height": 1350})
        page.set_content(page_html(rows, sports, today()))
        page.evaluate("document.fonts.ready")
        page.evaluate("""() => document.querySelectorAll('.row .name').forEach(n => {
            let size = 36; while (n.scrollWidth > n.clientWidth && size > 22) n.style.fontSize = --size + 'px'; })""")
        page.screenshot(path=str(out / "table.jpg"), type="jpeg", quality=95)
        browser.close()
    (out / "caption.txt").write_text(caption(rows, sports, today()), encoding="utf-8")
    (out / "rows.json").write_text(json.dumps(signature, indent=2, ensure_ascii=False), encoding="utf-8")
    for i, r in enumerate(rows, 1):
        print(f"{i:2} {r['name']:28} ${r['price']:.2f} {r['chg']:+.1f}%")
    weekly_post.output(ready="true")


def link():
    base = os.environ.get("IMAGE_BASE") or (
        f"https://raw.githubusercontent.com/{os.environ['GITHUB_REPOSITORY']}/{post_story.commit()}")
    return f"{base}/{(folder() / 'table.jpg').as_posix()}"


def summary():
    text = (folder() / "caption.txt").read_text(encoding="utf-8")
    title = "Preview only, will not post" if preview() else "This week's Fandom Table"
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
        f.write(f'## {title}\n\n<img src="{link()}" width="420">\n\n### Caption\n\n```\n{text}\n```\n')


def publish():
    if preview():
        sys.exit("A preview is never posted")
    reason = due()
    if reason:
        print(f"{reason}, not posting")
        return
    token = os.environ.get("IG_TOKEN", "").strip()
    user = os.environ.get("IG_USER_ID", "").strip()
    if not token or not user:
        sys.exit("IG_TOKEN or IG_USER_ID is missing from your repository secrets")
    url = link()
    try:
        urllib.request.urlopen(url, timeout=60).close()
    except urllib.error.URLError:
        sys.exit("The image link doesn't open. Is the repository public?")
    container = post_story.call(f"{user}/media", token, data={
        "image_url": url, "caption": (folder() / "caption.txt").read_text(encoding="utf-8")})["id"]
    weekly_post.wait_until_ready(container, token)

    # Record first: if the connection drops mid-publish, skip rather than double post
    before = state()
    record = {"posted": before["posted"] + [slot(today()).isoformat()],
              "last": json.loads((folder() / "rows.json").read_text(encoding="utf-8"))}
    STATE.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
    try:
        post_story.call(f"{user}/media_publish", token, data={"creation_id": container})
    except SystemExit:
        STATE.write_text(json.dumps(before, indent=2, ensure_ascii=False), encoding="utf-8")
        raise
    print("Fandom Table posted")


if __name__ == "__main__":
    {"build": build, "summary": summary, "publish": publish}[sys.argv[1]]()
