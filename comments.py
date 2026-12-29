"""Daily comment list: fan base bait checked against real BitHoops numbers, which never appear in the lines, on one phone page.

    python comments.py      writes site/index.html (published by GitHub Pages)

It only drafts. You read each line and post it yourself. Nothing here touches Instagram.
"""
import html
import json
from datetime import date, datetime, timedelta
from pathlib import Path

from playwright.sync_api import sync_playwright

from tuesday import MELBOURNE, Site, nickname

SITE = Path("site")
CARDS = 8
HANDLES = {
    "ATL": "atlhawks", "BOS": "celtics", "BKN": "brooklynnets", "CHA": "hornets", "CHI": "chicagobulls",
    "CLE": "cavs", "DAL": "dallasmavs", "DEN": "nuggets", "DET": "detroitpistons", "GSW": "warriors",
    "HOU": "houstonrockets", "IND": "pacers", "LAC": "laclippers", "LAL": "lakers", "MEM": "memgrizz",
    "MIA": "miamiheat", "MIL": "bucks", "MIN": "timberwolves", "NOP": "pelicansnba", "NYK": "nyknicks",
    "OKC": "okcthunder", "ORL": "orlandomagic", "PHI": "sixers", "PHX": "suns", "POR": "trailblazers",
    "SAC": "sacramentokings", "SAS": "spurs", "TOR": "raptors", "UTA": "utahjazz", "WAS": "washwizards",
}


def load():
    """Every active player with his price, season average and newest game."""
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        site = Site(browser, "bithoops")
        players = site.get("players?select=id,name,team_id,teams(name,abbr)&is_active=eq.true&order=id")
        rows = site.get("player_value_summary?select=player_id,season,games_played,season_avg,value,recent&order=player_id")
        browser.close()
    return players, rows


def build_pool(players, rows):
    season = max(r["season"] for r in rows)
    who = {p["id"]: p for p in players}
    pool = []
    for r in rows:
        p = who.get(r["player_id"])
        games = sorted((g for g in r["recent"] or [] if g.get("s", season) == season),
                       key=lambda g: (g.get("d") or "", g["r"]), reverse=True)
        if not p or not games or r["season"] != season or r["games_played"] < 5 or not p.get("teams"):
            continue
        price = float(r["value"])
        if price == 10.0:                      # still on the starting price
            continue
        pool.append({"name": p["name"], "abbr": p["teams"]["abbr"], "team": nickname("bithoops", p["teams"]),
                     "price": price, "avg": float(r["season_avg"] or 0), "last": float(games[0]["p"]), "scores": [float(g["p"]) for g in games],
                     "day": (games[0].get("d") or "")[:10]})
    return pool


FIRST = {"LeBron James", "Kyrie Irving", "Amen Thompson", "Ausar Thompson", "Luka Doncic", "Luka Dončić",
         "Giannis Antetokounmpo", "Zion Williamson", "Victor Wembanyama", "OG Anunoby", "Ja Morant", "Trae Young"}
SHORT = {"Giannis Antetokounmpo": "Giannis", "Victor Wembanyama": "Wemby", "Shai Gilgeous-Alexander": "SGA",
         "Anthony Edwards": "Ant", "Karl-Anthony Towns": "KAT"}


def call(full):
    """What a fan would type: a nickname, a first name for a few stars, otherwise the surname."""
    if full in SHORT:
        return SHORT[full]
    parts = [w for w in full.split() if w.rstrip(".") not in ("Jr", "Sr", "II", "III", "IV")]
    return parts[0] if full in FIRST else parts[-1]


WORDS = ["none", "one", "two", "three", "four", "five"]


def form(p):
    """The facts a take can stand on. Each game is compared with his own season average."""
    five, before = p["scores"][:5], p["scores"][1:5]
    ten = p["scores"][:10]
    return {"below": sum(x < p["avg"] for x in five), "above": sum(x > p["avg"] for x in five),
            "before_below": sum(x < p["avg"] for x in before), "before_above": sum(x > p["avg"] for x in before),
            "big": p["last"] >= p["avg"] * 1.4, "quiet": p["last"] <= p["avg"] * 0.6,
            "best": len(ten) == 10 and p["last"] >= max(ten), "worst": len(ten) == 10 and p["last"] <= min(ten)}


def lines(p, pool):
    """Up to three takes for one player. Each is a verdict plus the reason, with no prices or values."""
    name, f = call(p["name"]), form(p)
    takes = []                                    # strongest first
    if len(p["scores"]) < 5:
        return takes

    def vary(*ways):                              # same facts, different wording from card to card
        return ways[sum(map(ord, p["name"] + p["day"])) % len(ways)]

    def of_five(n):
        return "all of his last five" if n == 5 else f"{WORDS[n]} of his last five"

    def before(n):
        return "all four games" if n == 4 else f"{WORDS[n]} of the four games"

    if f["big"] and f["before_below"] >= 3:
        takes.append(f"one big night doesn't mean {name} is back. {before(f['before_below'])} before this were "
                     f"below his own standard 👀")
    elif f["big"] and f["above"] >= 3:
        takes.append(f"stop calling it a hot night, this is just {name}'s level now. {of_five(f['above'])} "
                     f"have been above his season average 🔥")
    elif f["quiet"] and f["before_above"] >= 3:
        takes.append(f"relax on {name}. that's a blip, {before(f['before_above'])} before it were above his "
                     f"season average")
    elif f["below"] >= 3 and p["last"] < p["avg"]:
        n = of_five(f["below"])
        takes.append(vary(
            f"this isn't an off night, {name} is in a slump. {n} have been below his season average 📉",
            f"{name} is not the same player right now. {n} under his season average, that's a pattern",
            f"people keep waiting for {name} to snap out of it. {n} below his season average says this is him lately",
            f"sorry but {name} is a worry. {n} haven't reached his season average 😬"))
    elif f["above"] >= 4:
        takes.append(f"{name} is on a genuine run, this isn't luck. {of_five(f['above'])} above his season "
                     f"average 🔥")
    if f["best"]:
        takes.append(f"that's {name}'s best game in his last ten, and i don't think he tops it any time soon")
    elif f["worst"]:
        takes.append(vary(f"that's {name}'s worst game in his last ten. can't keep calling these off nights 😬",
                          f"worst {name} has looked in ten games. time to be honest about it 📉"))
    mates = [m for m in pool if m["abbr"] == p["abbr"]]
    others = [m for m in mates if m["name"] != p["name"]]
    better = [m for m in others if m["avg"] >= p["avg"] * 1.15]
    if better:
        other = call(max(better, key=lambda m: m["avg"])["name"])
        takes.append(f"{other} has been clearly better than {name} this season. time to stop pretending it's close")
    elif len(mates) >= 5 and others and p["avg"] >= max(m["avg"] for m in others) * 1.15:
        takes.append(f"{name} is carrying this team. nobody else on the roster has been close this season")
    return takes[:3]


def why(p):
    """The facts on the card, so you can check a take before posting it."""
    f = form(p)
    last = "Big game" if f["big"] else "Quiet game" if f["quiet"] else "Normal game"
    return f"{last}. Last five: {f['above']} above his average, {f['below']} below (BitHoops numbers)"


def pick(pool, today):
    """The biggest surprises, good and bad, from the latest round of games."""
    latest = max((p["day"] for p in pool), default="")
    if not latest or date.fromisoformat(latest) < today - timedelta(days=2):
        return latest, []
    played = [p for p in pool if p["day"] == latest and p["avg"] >= 8]
    played.sort(key=lambda p: (abs(p["last"] - p["avg"]), p["avg"]), reverse=True)
    out, teams = [], {}
    for p in played:
        if len(out) < CARDS and teams.get(p["abbr"], 0) < 2 and lines(p, pool):
            teams[p["abbr"]] = teams.get(p["abbr"], 0) + 1
            out.append(p)
    return latest, out


PAGE = """<!doctype html><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex"><meta name="apple-mobile-web-app-title" content="Comments">
<title>BitFandom comments</title>
<style>
body{margin:0;background:#0b1630;color:#fff;font:16px -apple-system,system-ui,sans-serif;padding:16px}
h1{font-size:22px;margin:4px 0}small,.s{color:#9fb0d0}
.c{background:#15244a;border-radius:16px;padding:14px;margin:14px 0}.c.done{opacity:.35}
b{font-size:18px}.t{font-size:17px;line-height:1.4;margin:12px 0}
a,button{display:block;box-sizing:border-box;width:100%;text-align:center;border:0;border-radius:12px;padding:14px;
font:600 16px -apple-system,system-ui,sans-serif;text-decoration:none}
a{background:#f5b83d;color:#0b1630}.r{display:flex;gap:8px;margin-top:8px}button{background:#25396b;color:#fff}
</style>
<h1>Today's comments</h1><small>__SUB__</small><div id="list"></div>
<script>
const cards=__DATA__, day="__DAY__";
let done={};try{done=JSON.parse(localStorage.getItem("done-"+day))||{}}catch(e){}
const list=document.getElementById("list");
if(!cards.length)list.innerHTML="<p>No new games in the last two days.</p>";
for(const c of cards){
  let i=0;const d=document.createElement("div");d.className="c"+(done[c.name]?" done":"");
  d.innerHTML='<b></b> <span class="s"></span><div class="s"></div><div class="t"></div>'+
    '<a target="_blank" rel="noopener"></a><div class="r"><button>Another line</button><button>Done</button></div>';
  d.querySelector("b").textContent=c.name;d.querySelector("span").textContent=c.team;
  d.querySelector("div.s").textContent=c.stats;
  const t=d.querySelector(".t"),a=d.querySelector("a"),b=d.querySelectorAll("button");
  t.textContent=c.lines[0];a.href="https://www.instagram.com/"+c.handle+"/";a.textContent="Copy + open @"+c.handle;
  a.onclick=()=>{navigator.clipboard.writeText(c.lines[i])};
  if(c.lines.length<2)b[0].style.display="none";
  b[0].onclick=()=>{i=(i+1)%c.lines.length;t.textContent=c.lines[i]};
  b[1].onclick=()=>{d.classList.toggle("done");done[c.name]=d.classList.contains("done");
    try{localStorage.setItem("done-"+day,JSON.stringify(done))}catch(e){}};
  list.appendChild(d);
}
</script>"""


def make(players, rows, now):
    pool = build_pool(players, rows)
    latest, chosen = pick(pool, now.date())
    cards = [{"name": p["name"], "team": p["team"], "handle": HANDLES[p["abbr"]],
              "stats": why(p),
              "lines": lines(p, pool)} for p in chosen if p["abbr"] in HANDLES]
    sub = html.escape(f"Updated {now:%a %-d %b, %-I:%M%p}" + (f" · games of {date.fromisoformat(latest):%-d %b} (US)" if latest else ""))
    SITE.mkdir(exist_ok=True)
    page = (PAGE.replace("__SUB__", sub).replace("__DAY__", latest)
            .replace("__DATA__", json.dumps(cards).replace("<", "\\u003c")))
    (SITE / "index.html").write_text(page, encoding="utf-8")
    return cards


if __name__ == "__main__":
    print(f"{len(make(*load(), datetime.now(MELBOURNE)))} comments ready")
