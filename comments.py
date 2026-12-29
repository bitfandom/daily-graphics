"""Daily comment list: fan base bait checked against real BitHoops numbers, which never appear in the lines, on one phone page.

    python comments.py      writes site/index.html (published by GitHub Pages)

It only drafts. You read each line and post it yourself. Nothing here touches Instagram.
"""
import html
import json
import random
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


def form(p):
    """The facts a take can stand on. Each game is compared with his own season average."""
    five, before = p["scores"][:5], p["scores"][1:5]
    ten = p["scores"][:10]
    return {"below": sum(x < p["avg"] for x in five), "above": sum(x > p["avg"] for x in five),
            "before_below": sum(x < p["avg"] for x in before), "before_above": sum(x > p["avg"] for x in before),
            "big": p["last"] >= p["avg"] * 1.4, "quiet": p["last"] <= p["avg"] * 0.6,
            "best": len(ten) == 10 and p["last"] >= max(ten), "worst": len(ten) == 10 and p["last"] <= min(ten)}


# {n} is the player. Every list is only used when his numbers make it true.
BIG = ["{n} is COLD 🥶", "{n} woke up and chose VIOLENCE 😂", "put some RESPECT on {n}'s name 😤",
       "nah {n} was NOT playing 💀", "{n} really said watch this 😤", "{n} really DID THAT 🔥",
       "somebody check on the {n} haters 😂", "that {n} game was DISRESPECTFUL 😭", "more of THIS {n} please 🙏"]
BOUNCE = ["{n} definitely NEEDED that bounce back 😤", "FINALLY. that's the {n} game we been waiting on 😭",
          "{n} was DUE for one of those", "y'all got real quiet about {n} 😂", "{n} heard every word 😤"]
# Anything about a player's form names BitHoops. Reactions to a single game don't.
HOT = ["checked {n}'s form on BitHoops and yeah... it's SCARY 🔥", "{n}'s BitHoops form is no joke right now 😤",
       "BitHoops form been saying {n} is HIM. y'all just catching up 😂",
       "{n}'s form on BitHoops is just showing off at this point 😂", "BitHoops has {n} on a RUN. somebody stop him 😭",
       "y'all sleeping on {n}. go look at that BitHoops form 💀", "that {n} form on BitHoops is REAL 🔥",
       "not a fluke. BitHoops had {n}'s form climbing already 😤"]
BEST = ["best {n} has looked in ten games and it's not CLOSE 🥶", "that's {n}'s best game in ten. he was LOCKED IN 😤",
        "haven't seen {n} like that in a WHILE 🔥"]
BLIP = ["checked {n}'s form on BitHoops before panicking. he's FINE 😂",
        "BitHoops form still loves {n}. RELAX 😂", "one quiet night? {n}'s BitHoops form says calm DOWN 💀",
        "y'all turned on {n} FAST. BitHoops form says otherwise 💀",
        "{n}'s form on BitHoops is still good. one off night don't change that",
        "not y'all panicking. go check {n}'s BitHoops form 😂"]
COLD = ["checked {n}'s form on BitHoops and yeah... it's ROUGH 😭", "BitHoops form been dropping on {n}. NOT good 💀",
        "{n}'s BitHoops form is in the MUD 😭", "i'm worried. {n}'s form on BitHoops is REALLY not it 😭",
        "y'all still defending {n}?? go check that BitHoops form 💀", "{n}'s form on BitHoops is a CRY for help 😭",
        "BitHoops form don't lie. {n} is STRUGGLING 💀", "where did {n} GO? BitHoops form fell off a cliff 💀",
        "somebody wake {n} up. that BitHoops form is SCARY 💀",
        "{n} can't keep getting a PASS. look at his form on BitHoops 😤"]
WORST = ["that's {n}'s worst game in his last ten. can't keep calling these off nights 💀",
         "worst {n} has looked in ten games. that one was ROUGH 😭"]
BOUNCE_FORM = ["BitHoops had {n}'s form in the mud before this one. what a RESPONSE 🔥",
               "{n}'s BitHoops form NEEDED that 😭"]


def lines(p, pool):
    """A pool of comments for one player, in the voice of the most liked ones. Lines about form mention
    BitHoops. Each list is only used when his numbers back it up."""
    name, f = call(p["name"]), form(p)
    if len(p["scores"]) < 5:
        return []
    level = sum(p["scores"][:5]) / 5 / p["avg"]
    takes = []
    if f["big"]:
        takes += BIG + (BEST if f["best"] else [])
        if f["before_below"] >= 3:
            takes += BOUNCE + BOUNCE_FORM
        elif f["above"] >= 3:
            takes += HOT
    elif f["quiet"] and f["before_above"] >= 3:
        takes += BLIP
    elif f["worst"] or (f["below"] >= 3 and p["last"] < p["avg"] and level <= 0.85):
        takes += COLD + (WORST if f["worst"] else [])
    elif f["above"] >= 4 and level >= 1.15:
        takes += HOT

    mates = [m for m in pool if m["abbr"] == p["abbr"]]
    others = [m for m in mates if m["name"] != p["name"]]
    better = [m for m in others if m["avg"] >= p["avg"] * 1.15]
    if better:
        other = call(max(better, key=lambda m: m["avg"])["name"])
        takes += [f"{other} > {{n}} this season and it's not CLOSE 💀",
                  f"we really comparing {{n}} to {other}?? {other} has been WAY better this season 😂"]
    elif len(mates) >= 5 and others and p["avg"] >= max(m["avg"] for m in others) * 1.15:
        takes += ["{n} been CARRYING this team all season 😤", "this team without {n} this season?? don't even 💀"]

    mix = random.Random(f"{p['name']}{p['day']}")        # a different order for each player and game
    mix.shuffle(takes)
    return [t.replace("{n}'s", "{n}'" if name.endswith("s") else "{n}'s").replace("{n}", name) for t in takes]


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
#refresh{margin-top:10px}a{background:#f5b83d;color:#0b1630}.r{display:flex;gap:8px;margin-top:8px}button{background:#25396b;color:#fff}
</style>
<h1>Today's comments</h1><small>__SUB__</small><button id="refresh">&#8635; Refresh</button><div id="list"></div>
<script>
const cards=__DATA__, day="__DAY__";
let done={};try{done=JSON.parse(localStorage.getItem("done-"+day))||{}}catch(e){}
const list=document.getElementById("list");
// a new address each time, so the phone can't show its saved copy of the page
document.getElementById("refresh").onclick=()=>location.replace(location.pathname+"?t="+Date.now());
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
  const count=()=>{b[0].textContent="Another line ("+(i+1)+"/"+c.lines.length+")"};count();
  b[0].onclick=()=>{i=(i+1)%c.lines.length;t.textContent=c.lines[i];count()};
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
