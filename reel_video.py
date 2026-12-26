"""Turn one player's details into the Reel video and its cover image.

make(data, video_path, cover_path) is all that reels.py calls.
"""
import base64
import colorsys
import html
import io
import json
import random
import os
import re
import subprocess
import unicodedata
from pathlib import Path

import numpy as np
import soundfile as sf
from PIL import Image
from playwright.sync_api import sync_playwright

import make_graphics as g
import eleven
import speech_check

FPS, SR = 30, 24000
MODELS = Path("models")                 # downloaded by the workflow
FONTS_DIR = Path("node_modules/@fontsource")
# How the voice should say names it gets wrong (word -> phonetic spelling). Add a line to fix another
SAY = {
    "rebound": "ɹˈiːbaʊnd", "rebounds": "ɹˈiːbaʊndz",
    "Celtics": "sˈɛltɪks", "Celtic": "sˈɛltɪk", "76er": "sˌɛvənti sˈɪksɚ", "Spur": "spˈɜːɹ", "76ers": "sˌɛvənti sˈɪksɚz", "Spurs": "spˈɜːɹz",
    "Antetokounmpo": "ˌɑːntɛtəkˈuːmpoʊ", "Giannis": "jˈɑːnɪs", "Gobert": "ɡoʊbˈɛɹ", "Doncic": "dˈɑːntʃɪtʃ",
    "Luka": "lˈuːkə", "Jokic": "jˈoʊkɪtʃ", "Vucevic": "vˈuːtʃəvɪtʃ", "Nurkic": "nˈɜːɹkɪtʃ", "Zubac": "zˈuːbæts",
    "Porzingis": "pɔːɹzˈɪŋɡɪs", "Sengun": "ʃɛŋɡˈuːn", "Siakam": "siˈɑːkæm", "Shai": "ʃˈeɪ",
    "Gilgeous": "ɡˈɪldʒəs", "Wembanyama": "wˌɛmbənjˈɑːmə", "Valanciunas": "vˌælənsʃˈuːnəs",
    "Dejounte": "dəʒˈɑːnteɪ", "Jaquez": "hˈɑːkɛz", "Jaime": "hˈaɪmi", "Avdija": "ˈævdiːjə",
    "lock in the": "lˌɑkɪn ðə",          # "lock in" said softly, straight through
    "loyal": "lˈɔɪjəl",                  # two clear beats: loy-al
    "Kuminga": "kuːmˈɪŋɡə", "Herro": "hˈɪɹoʊ", "Podziemski": "pɑːdʒˈɛmski", "Edey": "ˈiːdi",
}
GREEN, RED = "#2FD17C", "#E5534B"
ACCENT = {"bithoops": "#DA874C", "bitfooty": "#DA336A", "bitfutbol": "#3BB273"}


def rise(a, top=1.25, span=0.4):
    """Tilt the pitch up over the end of a line, so a question sounds like one."""
    try:
        import parselmouth
        from parselmouth.praat import call
    except ImportError:                  # the reel still posts, just without the lift
        print("praat-parselmouth isn't installed: questions keep a flat ending")
        return a
    snd = parselmouth.Sound(a.astype(np.float64), SR)
    pitch = snd.to_pitch(0.01, 60, 300)
    f, times = pitch.selected_array["frequency"], pitch.xs()
    if not (f > 0).any():
        return a
    start = times[f > 0][-1] - span
    usual = np.median(f[(f > 0) & (times < start)]) if ((f > 0) & (times < start)).any() else np.median(f[f > 0])
    man = call(snd, "To Manipulation", 0.01, 60, 300)
    tier = call("Create PitchTier", "q", 0, snd.duration)
    for t, hz in zip(times, f):
        if not hz:
            continue
        if t >= start:                   # glide from where the voice is up to "top" times its usual pitch
            x = min((t - start) / span, 1.0)
            hz = (1 - x) * hz + x * max(hz, usual) * top
        call(tier, "Add point", float(t), float(hz))
    call([tier, man], "Replace pitch tier")
    return call(man, "Get resynthesis (overlap-add)").values[0].astype(np.float32)


# Short questions ("Would you trust this player?") sound odd on the last word, so they borrow "player" from
# a line where it sounds right.
DONOR = "Would you buy the dip on this player?"


def last_word_start(a):
    """The quiet instant where the lips close for the "p" of a final "player"."""
    step = int(SR * 0.005)
    end = np.where(np.abs(a) > 0.01)[0][-1]
    spots = range(max(end - int(SR * 0.65), 0), end - int(SR * 0.22), step)
    return min(spots, key=lambda i: float(np.square(a[i:i + 4 * step]).mean())) + 2 * step


def borrow_player(a, donor):
    head, tail = a[:last_word_start(a)].copy(), donor[last_word_start(donor):].copy()
    n = int(SR * 0.008)                                  # a tiny blend so the join can't click
    head[-n:] = head[-n:] * np.linspace(1, 0, n) + tail[:n] * np.linspace(0, 1, n)
    return np.concatenate([head, tail[n:]]).astype(np.float32)


def voiced(k, voice, sentence, speed):
    """One sentence, spoken, with the pronunciation fixes."""
    sentence = unicodedata.normalize("NFKD", sentence).encode("ascii", "ignore").decode()   # Doncic, Jokic
    ph = k.tokenizer.phonemize(sentence, "en-us")
    for word, sound in SAY.items():
        if re.search(rf"\b{word}\b", sentence):
            ph = ph.replace(k.tokenizer.phonemize(word, "en-us").strip(" ."), sound)
    a, sr = k.create(ph, voice=voice, speed=speed - (0.08 if sentence.endswith("?") else 0), is_phonemes=True)
    assert sr == SR
    return a


def say(k, voice, text, speed):
    parts = []                           # one sentence at a time; questions a little slower
    for sentence in re.split(r"(?<=[?.!])\s+", text.strip()):
        a = voiced(k, voice, sentence, speed)
        if sentence.endswith("?"):
            short = sentence.endswith("this player?") and len(sentence.split()) <= 8
            a = borrow_player(a, rise(voiced(k, voice, DONOR, speed))) if short else rise(a)
        parts += [a, np.zeros(int(SR * 0.1), np.float32)]
    a = np.concatenate(parts[:-1])
    loud = np.where(np.abs(a) > 0.004)[0]            # keep soft first and last sounds
    start = max(loud[0] - 1200, 0)
    say.last = (sum(len(x) for x in parts[:-2]) - start) / SR      # when the last sentence begins
    return a[start: loud[-1] + 2400]


def speak(lines, name):
    from kokoro_onnx import Kokoro
    k = Kokoro(str(MODELS / "kokoro-v1.0.onnx"), str(MODELS / "voices-v1.0.bin"))
    voice = 0.7 * k.get_voice_style("am_michael") + 0.3 * k.get_voice_style("am_onyx")
    out = {}
    speak.last = {}
    for key, text in lines.items():
        best = None
        for speed in (1.15, 1.06, 0.98, 1.1):        # slow down until it is heard correctly
            audio = say(k, voice, text, speed)
            share, numbers_ok, heard = speech_check.score(text, audio, SR, name)
            rank = (numbers_ok, share)
            if best is None or rank > best[0]:
                best = (rank, audio, heard, speed, say.last)
            if numbers_ok and share >= 0.99:
                break
        (numbers_ok, share), audio, heard, speed, speak.last[key] = best
        print(f"voice check {key}: {share:.0%} at speed {speed}{'' if numbers_ok else ', NUMBERS DIFFER'} | heard: {heard.strip()}")
        # the name line is mostly a name, so there is little to check
        if key != "who" and (share < 0.8 or not numbers_ok):
            raise SystemExit(f"The voiceover was not clear enough, so nothing was made.\nWanted: {text}\nHeard: {heard}")
        out[key] = audio
    return out


def narrate(data):
    """ElevenLabs where it is switched on, otherwise the built-in voice."""
    if eleven.active(data["sport"]):
        try:
            out, speak.last = eleven.speak(data["lines"], data["name"], data["sport"], data["reuse"])
            print("VOICE: ElevenLabs v3")
            return out
        except Exception as error:
            if os.environ.get("PREVIEW"):
                raise                      # a preview is for hearing the new voice, so never swap it quietly
            print(f"::warning::ElevenLabs failed, so the built-in voice was used: {error}")
    print("VOICE: built in")
    return speak(data["lines"], data["name"])


def timeline(dur):
    at = {"hook": 0.15}
    t2 = dur["hook"] + 0.3
    at["nums"] = t2 + 0.1
    t3 = at["nums"] + max(dur["nums"] + 0.25, 3.1)
    at["a1"] = t3 + 0.1
    at["a2"] = at["a1"] + dur["a1"] + 0.15
    c0 = at["a2"] + dur["a2"] + 0.2
    at["tell"] = c0
    step = max(dur["tell"] / 3, 0.7)
    counts = [c0, c0 + step, c0 + 2 * step]
    t4 = c0 + 3 * step + 0.1
    at["who"] = t4 + 0.15
    at["call"] = at["who"] + dur["who"] + 0.2
    at["cta"] = at["call"] + dur["call"] + 0.2
    end = at["cta"] + dur["cta"] + 0.7
    return at, dict(t2=t2, t3=t3, t4=t4, c=counts, a=[at["a1"], at["a2"], c0],
                    call=at["call"] + 0.4, name=at["who"] + 0.2, cta=at["cta"], end=end)


def uri(data, kind="image/png"):
    return f"data:{kind};base64," + base64.b64encode(data).decode()


def player_image(sport, verdict):
    side = "sell" if verdict == "SELL" else "buy"                  # a HOLD uses the buy pictures
    im = Image.open(random.choice(sorted(Path(sport, side).glob("*.png")))).convert("RGBA")
    alpha = im.getchannel("A").point(lambda v: 0 if v < 40 else v)
    im.putalpha(alpha)
    b = io.BytesIO()
    im.crop(alpha.getbbox()).save(b, "PNG")
    return uri(b.getvalue())


def fonts():
    css = ""
    for pkg, name, family, weight, style in (
            ("barlow-condensed", "barlow-condensed-latin-900-italic", "BC", 900, "italic"),
            ("inter", "inter-latin-700-normal", "IN", 700, "normal")):
        data = (FONTS_DIR / pkg / "files" / f"{name}.woff2").read_bytes()
        css += (f"@font-face{{font-family:'{family}';font-weight:{weight};font-style:{style};"
                f"src:url({uri(data, 'font/woff2')}) format('woff2')}}")
    return css


def history_chart(points):
    """points: [(date label, value)] oldest first. Green where the price rose, red where it fell."""
    values = [v for _, v in points]
    low, span = min(values), (max(values) - min(values)) or 1
    xs = [230 + i * 620 / (len(points) - 1) for i in range(len(points))]
    ys = [774 - (v - low) / span * 255 for v in values]
    out = ['<svg class="a" id="hist" width="1080" height="1920" style="left:0;top:0;font-family:IN">'
           '<rect x="160" y="385" width="760" height="485" rx="32" fill="#141724" stroke="#252A3B" stroke-width="3"/>'
           '<text x="540" y="440" text-anchor="middle" fill="#B9BECE" font-size="28" letter-spacing="3">HIS PRICE HISTORY</text>']
    stops = ""
    for i in range(1, len(points)):
        colour = GREEN if values[i] >= values[i - 1] else RED
        for x in (xs[i - 1], xs[i]):
            stops += f'<stop offset="{(x - 230) / 620:.3f}" stop-color="{colour}"/>'
    path = "M" + "L".join(f"{x:.0f},{y:.0f}" for x, y in zip(xs, ys))
    out.append(f'<defs><linearGradient id="hg" gradientUnits="userSpaceOnUse" x1="230" y1="0" x2="850" y2="0">{stops}'
               f'</linearGradient></defs><path id="hl" fill="none" stroke="url(#hg)" stroke-width="10" '
               f'stroke-linejoin="round" stroke-linecap="round" d="{path}"/>')
    show = {0, len(points) - 1, values.index(min(values)), values.index(max(values))}
    for i, ((day, value), x, y) in enumerate(zip(points, xs, ys)):
        colour = GREEN if i and value >= values[i - 1] else RED
        label = ""
        if i in show:
            label = (f'<text x="{x:.0f}" y="{y + 40 if y > 740 else y - 24:.0f}" text-anchor="middle" '
                     f'fill="#fff" font-size="30">${value:.2f}</text>')
        out.append(f'<g class="hp"><circle cx="{x:.0f}" cy="{y:.0f}" r="12" fill="#fff" stroke="{colour}" stroke-width="6"/>'
                   f'{label}<text x="{x:.0f}" y="845" text-anchor="middle" fill="#8A91A8" font-size="24">{day}</text></g>')
    return "".join(out) + "</svg>"


def captions(pairs):
    out = ""
    for top, bottom, colour in pairs + [("What would", '<span style="color:accent">you</span> do?', "#fff")]:
        out += f'<div class="cap big an" style="font-size:88px;top:885px"><div>{top}</div><div style="color:{colour}">{bottom}</div></div>'
    return out


# colours taken from the club's icon. Change a club here if its text is hard to read
TEAM_TEXT = {("bithoops", "CHA"): ("#6E45A8", "#48A5B8")}


def lift(colour):
    """Brightens a dark club colour enough to be read on the dark background. Black and grey are left alone."""
    c = colour.lstrip("#")
    c = "".join(x * 2 for x in c) if len(c) == 3 else c
    h, l, s = colorsys.rgb_to_hls(*(int(c[i:i + 2], 16) / 255 for i in (0, 2, 4)))
    if s < 0.15:
        return "#" + c
    rgb = colorsys.hls_to_rgb(h, max(l, 0.48), min(s, 0.75) if l < 0.48 else s)
    return "#" + "".join(f"{round(x * 255):02X}" for x in rgb)


def team_style(sport, code):
    """(icon painting, outline colour, colour 1, colour 2) for a team."""
    code = "NTH" if code == "NME" else code                          # North Melbourne
    icon = g.ICONS[sport].get(code) or ACCENT[sport]
    painting = re.sub(r"#[0-9A-Fa-f]{3,6}", lambda m: lift(m.group(0)), icon)
    if painting.startswith("linear-gradient(90deg") and " 50%" in painting:
        painting = painting.replace("(90deg", "(96deg", 1)          # the split leans with the italic
    colours = list(dict.fromkeys(re.findall(r"#[0-9A-Fa-f]{3,6}", painting)))
    if "gradient" not in painting:
        painting = f"linear-gradient({painting},{painting})"
    dark = lambda c: c.lower() in ("#000", "#000000", "#222", "#222222")
    rim = "#E8EAF0" if any(dark(c) for c in colours) else "#000"     # black needs a light edge to show
    text = ["#9AA0B0" if dark(c) else c for c in colours]
    one, two = TEAM_TEXT.get((sport, code)) or (text[0], text[1] if len(text) > 1 else "#FFFFFF")
    if (sport, code) in TEAM_TEXT:
        painting = f"linear-gradient(96deg,{one} 50%,{two} 50%)"
    return painting, rim, one, two


def page(d, t):
    name = html.escape(d["name"])
    size = 100
    if len(name) > 16:                   # long names go over two lines
        first, _, rest = name.partition(" ")
        name, size = f"{first}</div><div>{rest}", min(96, int(1500 / max(len(rest), 1)))
    up = d["change"] >= 0
    painting, rim, one, two = team_style(d["sport"], d.get("code", ""))
    label, _, value = d["clue"].partition(": ")
    clue = f'<span style="color:{one}">{label}:</span> <span style="color:{two}">{value}</span>'
    out = (Path(__file__).parent / "reel_page.html").read_text(encoding="utf-8")
    values = {
        "FONTS": fonts(), "LOGO": "data:image/png;base64," + g.LOGOS[d["sport"]],
        "FANDOM": "data:image/png;base64," + g.FANDOM_LOGO, "PLAYER": player_image(d["sport"], d["verdict"]),
        "PRICE": f"${d['price']:.2f}", "H1": d["screen"][0], "H2": d["screen"][1], "CLUE": clue,
        "CLUESIZE": str(min(86, int(1500 / len(d["clue"])))), "NAME": name, "NAMESIZE": str(size),
        "VERDICT": d["verdict"], "REASON": html.escape(d["reason"]),
        "VCOLOUR": {"BUY": GREEN, "SELL": RED}.get(d["verdict"], "#fff"),
        "TREND": GREEN if up else RED, "BASE": "1385" if up else "1245", "SLOPE": "-135" if up else "135",
        "HISTORY": history_chart(d["history"]), "CAPTIONS": captions(d["captions"]),
        "T": json.dumps(t), "V": json.dumps([d["price"], d["season"], d["last"], d["change"], d["history"][-2:][0][1]]),
    }
    out = re.sub(r"__([A-Z0-9]+)__", lambda m: values.get(m.group(1), m.group(0)), out)
    colour = ACCENT[d["sport"]]                       # the page is drawn in BitHoops orange: swap it
    rgb = ",".join(str(int(colour[i:i + 2], 16)) for i in (1, 3, 5))
    out = out.replace("color:accent", f"color:{colour}").replace("#DA874C", colour)
    dim = ",".join(str(int(int(colour[i:i + 2], 16) * 0.45)) for i in (1, 3, 5))    # outer background glow
    out = out.replace("218,135,76", rgb).replace("255,150,70", rgb).replace("120,55,20", dim)
    return out.replace("__RIMW__", ".14em" if rim == "#000" else ".07em").replace("__RIM__", rim).replace("</style>", f".qm .qf{{background-image:{painting}}}</style>", 1)


def soundtrack(voice, at, t):
    mix = np.zeros(int(t["end"] * SR) + SR, np.float32)       # sound effects
    speech = np.zeros_like(mix)

    def add(a, start, into=mix):
        i = int(start * SR)
        into[i:i + len(a)] += a

    for key, a in voice.items():
        add(a * 0.95, at[key], speech)

    def tone(f, length, vol):
        x = np.arange(int(length * SR)) / SR
        return (vol * np.sin(2 * np.pi * f * x) * np.exp(-x * 5 / length)).astype(np.float32)

    for i in range(14):                  # the price ticking from its old value to the new one
        add(tone(1500, 0.03, 0.09), 1.05 + i * 0.105)
    add(tone(990, 0.3, 0.16), 2.5)
    for c in t["c"]:
        add(tone(1100, 0.11, 0.4), c - 0.02)
    for i in range(18):                  # soft ticks as the numbers climb
        add(tone(1700, 0.03, 0.07), t["t2"] + 0.15 + i * 0.14)
    noise = np.random.default_rng(1).standard_normal(int(0.45 * SR)).astype(np.float32)
    noise = np.convolve(noise, np.ones(12) / 12, "same") * np.sin(np.linspace(0, np.pi, len(noise))) ** 2
    add((noise * 0.28).astype(np.float32), t["name"] - 0.1)
    add(tone(660, 0.5, 0.2) + tone(990, 0.5, 0.14), t["call"])
    talking = np.convolve((np.abs(speech) > 0.01).astype(np.float32), np.ones(2400) / 2400, "same")
    mix = speech + mix * (1 - 0.75 * np.clip(talking * 4, 0, 1))
    mix = mix[:int(t["end"] * SR)]
    return mix / max(1.0, np.abs(mix).max() / 0.97)


# the player runs from under the logo down behind the next feature (number tiles, then "Our experts"),
# with the position or name laid over him. The picture and that label move together
SIT_ON_TEXT = """(()=>{
  const c=document.createElement('canvas').getContext('2d');
  const top=e=>parseFloat(getComputedStyle(e).top);
  const call=document.getElementById('call'), css=getComputedStyle(call), size=parseFloat(css.fontSize);
  c.font=`italic 900 ${size}px BC`;
  const m=c.measureText(call.textContent.toUpperCase());
  const baseline=(size-m.fontBoundingBoxAscent-m.fontBoundingBoxDescent)/2+m.fontBoundingBoxAscent;
  const ends={'#s2':top(document.querySelector('#s2 .tile'))+30,
              '#s4':top(call)+baseline-m.actualBoundingBoxAscent+14};
  const pairs=['#s2','#s4'].map(id=>{
    const who=document.querySelector(id+' .who');
    const text=id==='#s4'?document.getElementById('name'):document.querySelector(id+' .cap');
    text.style.justifyContent='flex-start';
    who.style.left='40px'; who.style.width='1000px';   // wide enough that the head stays under the logo
    who.style.height=(ends[id]-top(who))+'px';
    return [who,text];
  });
  // where the picture itself sits inside an element's box
  const fit=e=>{const b=getComputedStyle(e), W=parseFloat(b.width), H=parseFloat(b.height),
      k=Math.min(W/e.naturalWidth,H/e.naturalHeight), w=e.naturalWidth*k, h=e.naturalHeight*k;
    return {x:parseFloat(b.left)+(W-w)/2, y:top(e)+H-h, w, h, left:parseFloat(b.left), top:top(e), W, H};};
  const first=fit(document.getElementById('sil')), second=fit(document.querySelector('#s2 .who'));
  const q=document.querySelectorAll('#s2 .t')[0];
  const draw=window.render;
  window.render=t=>{draw(t); const y=9*Math.sin(t*2.2)+'px';
    pairs.forEach(([who,text])=>{who.style.transform='none'; who.style.translate='0 '+y; text.style.translate='0 '+y;});
    if(t>=T.t2 && t<T.t3){
      // the hidden player glides from his opening spot to his spot above the numbers
      const x=Math.min(1,(t-T.t2)/0.7), p=x<.5?4*x*x*x:1-Math.pow(-2*x+2,3)/2;
      document.getElementById('s2').style.transform='none';
      const grow=1+0.012*T.t2, cx=first.left+first.W/2, cy=first.top+first.H/2;   // as he was last seen
      const from={x:cx+(first.x-cx)*grow, y:cy+(first.y-cy)*grow, w:first.w*grow};
      const who=pairs[0][0];
      who.style.transformOrigin=`${second.x-second.left}px ${second.y-second.top}px`;
      who.style.transform=`translate(${(from.x-second.x)*(1-p)}px,${(from.y-second.y)*(1-p)}px) scale(${1+(from.w/second.w-1)*(1-p)})`;
      q.style.transform=`translateY(${-30*(1-p)}px) scale(${1+(290/240-1)*(1-p)})`;
      document.querySelectorAll('#s2 .cap, #s2 .tile').forEach(e=>e.style.opacity=Math.max(0,(x-.35)/.65));
    }
  };
})()"""


PAINT_MARK = """(()=>{
  const c=document.createElement('canvas').getContext('2d');
  document.querySelectorAll('.qf').forEach(e=>{
    const size=parseFloat(getComputedStyle(e).fontSize);
    c.font=`italic 900 ${size}px BC`;
    const m=c.measureText('?'), base=(size-m.fontBoundingBoxAscent-m.fontBoundingBoxDescent)/2+m.fontBoundingBoxAscent;
    e.style.backgroundSize=`${m.actualBoundingBoxLeft+m.actualBoundingBoxRight}px ${m.actualBoundingBoxAscent+m.actualBoundingBoxDescent}px`;
    e.style.backgroundPosition=`${0.2*size-m.actualBoundingBoxLeft}px ${base-m.actualBoundingBoxAscent}px`;
  });
})()"""


# screens are hidden until their turn, and hidden text has no width, so show each one while measuring
FIT_TEXT = """(()=>{
  const screens=[...document.querySelectorAll('.s')];
  screens.forEach(x=>x.style.display='block');
  document.querySelectorAll('.cap>div, #call').forEach(e=>{
    const limit=780;
    e.style.whiteSpace='nowrap';
    const width=()=>{const r=document.createRange(); r.selectNodeContents(e); return r.getBoundingClientRect().width;};
    let size=parseFloat(getComputedStyle(e).fontSize);
    const shown=e.style.transform; e.style.transform='none';
    while(width()>limit && size>40) e.style.fontSize=(size-=2)+'px';
    e.style.transform=shown;
  });
  screens.forEach(x=>x.style.display='');
})()"""


def make(data, video, cover):
    voice = narrate(data)
    at, t = timeline({k: len(v) / SR for k, v in voice.items()})
    t["stick"] = at["hook"] + speak.last["hook"]               # "Stick around...": BUY and SELL take over
    sf.write("reel_audio.wav", soundtrack(voice, at, t), SR)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        view = browser.new_page(viewport={"width": 1080, "height": 1920})
        view.set_content(page(data, t))
        view.evaluate("Promise.all([...document.fonts].map(f=>f.load()))"
                      ".then(()=>Promise.all([...document.images].map(i=>i.decode())))")
        # shrink any line that is too wide, so every line stays centred
        view.evaluate(FIT_TEXT)
        view.evaluate(SIT_ON_TEXT)
        view.evaluate(PAINT_MARK)
        ff = subprocess.Popen(
            ["ffmpeg", "-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", str(FPS), "-i", "-",
             "-i", "reel_audio.wav", "-af", "loudnorm=I=-15:TP=-1.5", "-ar", "48000", "-c:a", "aac", "-b:a", "192k",
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p",
             "-movflags", "+faststart", str(video)], stdin=subprocess.PIPE)
        for i in range(int(t["end"] * FPS)):
            view.evaluate(f"render({i / FPS})")
            ff.stdin.write(view.screenshot(type="jpeg", quality=92))
        ff.stdin.close()
        if ff.wait():
            raise SystemExit("The video could not be made")
        # The cover is the opening frame with the question in place of "stick around"
        view.evaluate("""render(2.5);
          const s=document.getElementById('stick'); s.textContent='BUY, SELL OR HOLD?'; s.className='t big';
          s.style.cssText='top:1465px;font-size:104px;opacity:1;color:#fff;text-shadow:0 6px 30px #080A10';""")
        view.screenshot(path=str(cover), type="jpeg", quality=92)
        browser.close()
    Path("reel_audio.wav").unlink()
    return t["end"]
