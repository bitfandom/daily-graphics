"""The reel voiceover from ElevenLabs. Lines that repeat are recorded once, kept in voice_cache/ and reused."""
import hashlib
import json
import os
import re
import subprocess
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np

import speech_check

SR = 24000
MODEL = "eleven_v3"                       # Zane: v3 only, never another ElevenLabs model
VOICES = {"bithoops": "AIJ0ViCZ83NSXLNIERjD", "bitfutbol": "j9jfwdrw7BRfcR43Qohk"}
APPROVED = {"bithoops"}                        # add a sport here once its preview sounds right; until then previews only
TAGS = {"hook": "[excited, faster] "}     # the opening only
PLAIN = "[confident, faster] "             # every other line shares one direction, so the voice stays the same
TOP_PITCH = {"bithoops": 145}              # Hz: a take pitched above this sounds like a different voice
TAG_FOR = {"Stay tuned to hear what our experts would do.": "[excited, upbeat, faster] ",     # kept from sounding eerie
           "Trade your favourite athletes for free at bit fandom dot com.": "[excited, faster] "}   # as the opening
RETAKE = {"Trade your favourite athletes for free at bit fandom dot com.": "take2"}     # record afresh, not an old take
SAY_AS = {"76ers": "Seventy-Sixers", "76er": "Seventy-Sixer", "Jokic": "Yo-kitch", "Doncic": "Don-chich", "Celtics": "Sell-tics", "Celtic": "Sell-tic",
          "rebounds": "ree-bounds", "rebound": "ree-bound"}
CACHE = Path("voice_cache")


def active(sport):
    ready = sport in APPROVED or os.environ.get("PREVIEW")
    return bool(os.environ.get("ELEVENLABS_API_KEY") and sport in VOICES and ready)


def compact(text):
    """"thirteen dollars and seventy cents" -> "$13.70": fewer characters, so fewer credits."""
    ones = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
            "sixteen seventeen eighteen nineteen").split()
    tens = "twenty thirty forty fifty sixty seventy eighty ninety".split()
    value = {w: i for i, w in enumerate(ones)}
    for i, t in enumerate(tens, 2):
        value[t] = i * 10
        value.update({f"{t} {w}": i * 10 + n for n, w in enumerate(ones[1:10], 1)})
    number = r"\b(" + "|".join(sorted(value, key=len, reverse=True)) + r")"
    money = lambda m: f"${value[m[1]]}" + (f".{value[m[2]]:02d}" if m[2] else "")
    text = re.sub(number + r" dollars?(?: and " + number[2:] + r" cents?)?\b", money, text)
    return re.sub(number + r" percent\b", lambda m: f"{value[m[1]]}%", text)


def request(voice, text):
    req = urllib.request.Request(
        f"https://api.elevenlabs.io/v1/text-to-speech/{voice}?output_format=mp3_44100_128",
        data=json.dumps({"text": text, "model_id": MODEL}).encode(),
        headers={"xi-api-key": os.environ["ELEVENLABS_API_KEY"], "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=120) as response:
            return response.read()
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"ElevenLabs refused ({error.code}): {error.read().decode(errors='replace')[:300]}")


def samples(mp3):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", "pipe:0", "-f", "f32le", "-ac", "1", "-ar", str(SR), "pipe:1"],
                         input=mp3, capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32)


def ending(mp3):
    """How loud the very end is. ElevenLabs v3 sometimes stops mid-word; a finished line dies away to near silence."""
    return float(np.sqrt(np.mean(samples(mp3)[-int(SR * 0.03):] ** 2)))


def pitch(audio):
    """How high the voice sits, in Hz (the middle value across the line)."""
    try:
        import parselmouth
    except ImportError:
        return 0.0
    found = parselmouth.Sound(audio.astype(np.float64), SR).to_pitch(0.01, 60, 450).selected_array["frequency"]
    return float(np.median(found[found > 0])) if (found > 0).any() else 0.0


def decode(mp3):
    """MP3 to samples, keeping the whole tail, with the loudness matched so joins sound even."""
    a = samples(mp3)
    loud = np.where(np.abs(a) > 0.006)[0]
    if not len(loud):
        raise RuntimeError("ElevenLabs sent back silence")
    end = np.where(np.abs(a) > 0.001)[0][-1]                  # the quiet tail of the last word counts too
    a = a[max(loud[0] - 1200, 0): end + int(SR * 0.15)].copy()
    a *= 0.09 / max(float(np.sqrt(np.mean(a[np.abs(a) > 0.01] ** 2))), 1e-4)
    a[-240:] *= np.linspace(1, 0, 240)                        # no click at the join
    return np.concatenate([np.clip(a, -0.97, 0.97), np.zeros(int(SR * 0.05), np.float32)]).astype(np.float32)


def chunks(text, reuse):
    """A repeated sentence on its own (so it can be saved); the fresh ones in between kept together."""
    out = []
    for sentence in re.split(r"(?<=[?.!])\s+", text.strip()):
        saved = sentence in reuse
        if out and not saved and not out[-1][1]:
            out[-1][0] += " " + sentence
        else:
            out.append([sentence, saved])
    return out


def clip(voice, key, sentence, saved, name, top):
    def written(body):
        for word, sound in SAY_AS.items():
            body = re.sub(rf"\b{word}\b", sound, body)
        return TAG_FOR.get(sentence, TAGS.get(key, PLAIN)) + body + " ..."     # the dots give the last word room

    script = written(compact(sentence))
    slug = "-".join(re.findall(r"[a-z]+", sentence.lower()))[:50]
    path = CACHE / voice / f"{slug}-{hashlib.sha1((MODEL + script + RETAKE.get(sentence, "")).encode()).hexdigest()[:8]}.mp3"
    if saved and path.exists():
        print(f"  reused: {sentence}")
        return decode(path.read_bytes())
    spare = None                                                             # clear, but too high or clipped
    for attempt in (script, written(sentence), script):                      # second go spells the numbers out
        mp3 = request(voice, attempt)
        audio, tail = decode(mp3), ending(mp3)
        share, numbers_ok, heard = speech_check.score(sentence, audio, SR, name)
        height = pitch(audio)
        high, short = height > top, tail > 0.012
        slow = len(audio) / SR > 1.2 + 0.07 * len(sentence)             # dragged out, or long pauses
        print(f"  voice check {key}: {share:.0%}{'' if numbers_ok else ', NUMBERS DIFFER'}"
              f"{', TOO HIGH' if high else ''}{', TOO SLOW' if slow else ''}{', ENDS ABRUPTLY' if short else ''} "
              f"({height:.0f} Hz, {len(attempt)} characters) | heard: {heard.strip()}")
        if key == "who" or (share >= 0.8 and numbers_ok):
            if not high and not short and not slow:
                if saved:                                                    # only good takes are kept
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(mp3)
                return audio
            flaw = (short, slow, max(height - top, 0), tail)
            if spare is None or flaw < spare[0]:
                spare = (flaw, audio)
    if spare:
        print(f"::warning::This line may sound different or end early and was not saved: {sentence}")
        return spare[1]
    raise RuntimeError(f"ElevenLabs audio was not clear enough for: {sentence}")


def speak(lines, name, sport, reuse):
    """({line: audio}, {line: seconds before its last sentence starts})"""
    out, last = {}, {}
    gap = np.zeros(int(SR * 0.12), np.float32)
    for key, text in lines.items():
        parts = []
        for sentence, saved in chunks(text, reuse):
            parts += [clip(VOICES[sport], key, sentence, saved, name, TOP_PITCH.get(sport, 999)), gap]
        out[key] = np.concatenate(parts[:-1])
        last[key] = sum(len(p) for p in parts[:-2]) / SR
    return out, last
