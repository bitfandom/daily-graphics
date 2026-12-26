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
APPROVED = set()                          # add a sport here once its preview sounds right; until then previews only
TAGS = {"hook": "[excited] ", "nums": "[confident] ", "tell": "[curious] ", "call": "[confident] ", "cta": "[excited] "}
SAY_AS = {"Jokic": "Yo-kitch", "Doncic": "Don-chich"}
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


def decode(mp3):
    """MP3 to samples, with the silent ends trimmed and the loudness matched so joins sound even."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", "pipe:0", "-f", "f32le", "-ac", "1", "-ar", str(SR), "pipe:1"],
                         input=mp3, capture_output=True, check=True).stdout
    a = np.frombuffer(raw, np.float32)
    loud = np.where(np.abs(a) > 0.006)[0]
    if not len(loud):
        raise RuntimeError("ElevenLabs sent back silence")
    a = a[max(loud[0] - 1200, 0): loud[-1] + 2400].copy()
    a *= 0.09 / max(float(np.sqrt(np.mean(a[np.abs(a) > 0.01] ** 2))), 1e-4)
    return np.clip(a, -0.97, 0.97).astype(np.float32)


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


def clip(voice, key, sentence, saved, name):
    def written(body):
        for word, sound in SAY_AS.items():
            body = re.sub(rf"\b{word}\b", sound, body)
        return TAGS.get(key, "") + body

    script = written(compact(sentence))
    slug = "-".join(re.findall(r"[a-z]+", sentence.lower()))[:50]
    path = CACHE / voice / f"{slug}-{hashlib.sha1((MODEL + script).encode()).hexdigest()[:8]}.mp3"
    if saved and path.exists():
        print(f"  reused: {sentence}")
        return decode(path.read_bytes())
    for attempt in (script, written(sentence)):          # second go spells the numbers out
        mp3 = request(voice, attempt)
        audio = decode(mp3)
        share, numbers_ok, heard = speech_check.score(sentence, audio, SR, name)
        print(f"  voice check {key}: {share:.0%}{'' if numbers_ok else ', NUMBERS DIFFER'} ({len(attempt)} characters) | heard: {heard.strip()}")
        if key == "who" or (share >= 0.8 and numbers_ok):
            if saved:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(mp3)
            return audio
    raise RuntimeError(f"ElevenLabs audio was not clear enough for: {sentence}")


def speak(lines, name, sport, reuse):
    """({line: audio}, {line: seconds before its last sentence starts})"""
    out, last = {}, {}
    gap = np.zeros(int(SR * 0.12), np.float32)
    for key, text in lines.items():
        parts = []
        for sentence, saved in chunks(text, reuse):
            parts += [clip(VOICES[sport], key, sentence, saved, name), gap]
        out[key] = np.concatenate(parts[:-1])
        last[key] = sum(len(p) for p in parts[:-2]) / SR
    return out, last
