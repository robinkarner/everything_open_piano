"""How clear was a recording? Compares the found notes with the sound and explains the result in plain words.

The number says how much of the sound the found notes explain. It is not a hit rate: the notes are often better than it suggests.
The measures were calibrated with tools/check_quality.py: piano pieces with known notes, mixed with noise, drums, strings and voices.
Twelve real solo recordings (Chopin preludes, Musopen, CC0) explain 75 to 90%, less than generated sound.
"""
import numpy as np

SIZE, HOP, RATE = 4096, 2048, 22050


def spectrum(audio: np.ndarray, sr: int) -> np.ndarray:
    mono = audio.mean(1)
    mono = mono[:len(mono) // 2 * 2].reshape(-1, 2).mean(1) if sr == 2 * RATE else np.interp(np.arange(int(len(mono) * RATE / sr)) * sr / RATE, np.arange(len(mono)), mono)
    n = max(1, 1 + (len(mono) - SIZE) // HOP)
    mono = np.pad(mono, (0, max(0, SIZE - len(mono)))).astype(np.float32)
    win = np.hanning(SIZE).astype(np.float32)
    return np.stack([np.abs(np.fft.rfft(mono[i * HOP:i * HOP + SIZE] * win)) ** 2 for i in range(n)]).astype(np.float32)


def measure(audio: np.ndarray, sr: int, notes: list[dict], cents: float = 0.0) -> dict:
    """notes: pitch, start, end, velocity in the time of the recording."""
    P = spectrum(audio, sr)
    freq = np.arange(P.shape[1]) * RATE / SIZE
    lo, hi = np.searchsorted(freq, 110), np.searchsorted(freq, 3000)
    # Share of the sound that sits on the overtones of the found notes, against what would land there by chance
    mask = np.zeros(P.shape, bool)
    for n in notes:
        a, b = int(max(0, n["start"] * RATE / HOP - 1)), int((n["end"] + 0.35) * RATE / HOP) + 1
        f0 = 440 * 2 ** ((n["pitch"] - 69 + cents / 100) / 12)
        for h in range(1, 17):
            f = f0 * h * (1 + 0.0002 * h * h)
            if f > 3000:
                break
            w = max(1.6 * RATE / SIZE, f * 0.012)
            mask[a:b, int(np.ceil((f - w) * SIZE / RATE)):int((f + w) * SIZE / RATE) + 1] = True
    band, m = P[:, lo:hi], mask[:, lo:hi]
    e = band.sum(1)
    live = e > e.max() * 1e-4
    on, chance = (band * m).sum(1)[live] / np.maximum(e[live], 1e-12), m[live].mean(1)
    fit = np.clip((on - chance) / np.maximum(0.05, 1 - chance), -0.5, 1)
    w = np.sqrt(e[live])
    explained = float((fit * w).sum() / w.sum()) if live.any() else 0.0
    # Sound between the partials that is there all the time: hiss, hum, room
    level = 10 * np.log10(P[:, lo:hi].mean(1) + 1e-12)
    floor = 10 * np.log10(np.nanmedian(np.where(m, np.nan, band), axis=1) + 1e-12)
    snr = float(np.percentile(level, 75) - np.nanpercentile(floor, 40))
    peak = float(np.abs(audio).max())
    clip = float((np.abs(audio) > 0.985 * peak).mean()) if peak > 0.5 else 0.0
    v = np.array([n["velocity"] for n in notes] or [0])
    return {"explained": explained, "snr": snr, "clip": clip, "peak": peak, "density": len(notes) / max(1, len(audio) / sr),
            "faint": float((v < 0.5 * np.median(v)).mean()), "short": float(np.mean([n["end"] - n["start"] < 0.07 for n in notes] or [0]))}


def verdict(m: dict) -> dict:
    """The report for the player: a number from 0 to 100, a headline, one sentence and the reasons."""
    e, snr = m["explained"], m["snr"]
    trust = float(np.interp(e, [0, 0.1, 0.35, 0.6, 0.74, 0.85], [3, 15, 50, 70, 88, 98]))
    if snr < 24:
        trust -= min(25, (24 - snr) * 1.5)
    trust -= 10 * (m["clip"] > 0.002)
    if m["density"] < 0.15:
        trust = min(trust, 20)
    trust = int(round(max(1, min(99, trust))))
    points = []
    say = lambda kind, text: points.append({"kind": kind, "text": text})
    if m["density"] < 0.15 or e < 0.12:
        say("bad", "Hardly any piano was found. Is there really a piano in this recording?")
    elif e >= 0.74:
        say("good", "Almost everything you hear is piano.")
    elif e >= 0.6:
        say("warn", "Mostly piano, with a little of something else: other instruments, a voice, or a lot of echo.")
    else:
        say("bad", "Besides the piano there is a lot of other sound, for example singing, strings or drums. Some of it may have turned into wrong notes. A version for piano alone works better.")
    if snr < 16:
        say("bad", "The background is noisy. Quiet notes may be missing.")
    elif snr < 24:
        say("warn", "There is some background noise. Very quiet notes may be missing.")
    else:
        say("good", "The background is quiet.")
    if m["peak"] < 0.05:
        say("warn", "The recording is very quiet. Turn it up at the source if you can.")
    if m["clip"] > 0.002:
        say("warn", "The recording is distorted because it was too loud. A quieter copy works better.")
    if m["density"] > 14:
        say("warn", "Very many notes at once. Fast runs and full chords are the most likely places for mistakes.")
    if m["short"] > 0.3 and e < 0.5:  # in fast pieces short notes are normal
        say("warn", "Many notes are extremely short, which is a typical sign of wrong notes.")
    sound = "Very clear recording" if trust >= 88 else "Fairly clear recording" if trust >= 60 else "Unclear recording" if trust >= 25 else "Hardly any piano"
    summary = ("The notes should be close to the original." if trust >= 88 else "Most notes should fit, but expect some mistakes." if trust >= 60
               else "Expect wrong and missing notes. Listen to it first, and look for a clearer version." if trust >= 25 else "This will probably not be fun to practice. Look for a version with piano alone.")
    return {"trust": trust, "sound": sound, "summary": summary, "points": points}
