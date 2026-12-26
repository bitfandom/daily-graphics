"""Listen back to each spoken line with speech recognition, so unclear audio never gets posted."""
import difflib
import re
from pathlib import Path

ASR = Path("models/sherpa-onnx-whisper-base.en")
ONES = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
        "sixteen seventeen eighteen nineteen").split()
TENS = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()
# words that transcripts write as symbols or split differently
SKIP = {"dollar", "dollars", "cent", "cents", "and", "a", "oh", "bit", "fandom", "bitfandom", "dot", "com", "bitfandomcom"}
NUMBERS = set(ONES + TENS[2:] + ["hundred"])
_recogniser = None


def spell(n):
    if n < 20:
        return ONES[n]
    if n < 100:
        return TENS[n // 10] + (" " + ONES[n % 10] if n % 10 else "")
    return ONES[n // 100] + " hundred" + (" " + spell(n % 100) if n % 100 else "")


def words(text):
    text = text.lower().replace("favourite", "favorite").replace("\u2019", "'").replace("%", " percent")
    text = re.sub(r"\bwon\b", "one", text)                  # sounds the same, so often written back as "1"
    text = text.replace("sixer", "six er")               # "76er" may come back spelt either way
    text = re.sub(r"\$\s*(\d+)\.(\d\d)", lambda m: f"{m[1]} {int(m[2]) or ''}", text)
    text = re.sub(r"\d+", lambda m: f" {spell(int(m[0]))} " if int(m[0]) < 1000 else m[0], text)
    return [w for w in re.findall(r"[a-z']+", text.replace("-", " ")) if w not in SKIP]


def transcribe(audio, rate):
    global _recogniser
    import sherpa_onnx
    if _recogniser is None:
        _recogniser = sherpa_onnx.OfflineRecognizer.from_whisper(
            encoder=str(ASR / "base.en-encoder.int8.onnx"), decoder=str(ASR / "base.en-decoder.int8.onnx"),
            tokens=str(ASR / "base.en-tokens.txt"), num_threads=2)
    stream = _recogniser.create_stream()
    stream.accept_waveform(rate, audio)
    _recogniser.decode_stream(stream)
    return stream.result.text


def score(expected, audio, rate, name=""):
    """(how much of the line was understood 0 to 1, were all numbers right, what was heard)"""
    heard = transcribe(audio, rate)
    ignore = set(words(name))                      # player names are often spelt differently
    want = [w for w in words(expected) if w not in ignore]
    got = [w for w in words(heard) if w not in ignore]
    match = difflib.SequenceMatcher(None, want, got, autojunk=False)
    share = sum(b.size for b in match.get_matching_blocks()) / max(len(want), 1)
    numbers_ok = [w for w in want if w in NUMBERS] == [w for w in got if w in NUMBERS]
    return share, numbers_ok, heard
