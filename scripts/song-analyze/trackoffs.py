"""Where each track of a set really starts: its sound is looked for in a recording of the song played with these tracks.

A team's own part (backing vocals, a shout) is often exported from its first note, without the silence before it: played from zero it
sounds a minute early. The recording holds the very same sound, so phase correlation gives the place to a millisecond — or nothing."""
import numpy as np

SR, N = 11025, 1 << 23
SURE = 40      # у скільки разів пік вищий за шум: справжні — 50…480, випадкові — до 25


def spectrum(x):
    X = np.fft.rfft(x, N); f = np.fft.rfftfreq(N, 1 / SR); X[(f < 250) | (f > 4000)] = 0; a = np.abs(X)
    return X / (a + 1e-9 * a.max() + 1e-6)


def find(track, rec):
    """(де в записі починається доріжка, с; певність). rec — spectrum(запису)."""
    if not len(track) or not np.abs(track).max() > 1e-4: return 0.0, 0.0
    c = np.fft.irfft(rec * np.conj(spectrum(track)), N); k = int(c.argmax())
    return (k if k < N // 2 else k - N) / SR, float(c[k] / (c.std() + 1e-12))


def compare(got, now):
    """got — {доріжка: (місце, певність)}, now — {доріжка: нинішній зсув, мс}. Спільний початок — той, де стоїть більшість певних доріжок.
    → (початок, с | None; {доріжка: новий зсув, мс} — лише тих, що стоять не там)."""
    sure = {k: p for k, (p, s) in got.items() if s >= SURE}
    at = {k: p - (now.get(k) or 0) / 1000 for k, p in sure.items()}
    if len(at) < 3: return None, {}
    near = {k: [q for q in at.values() if abs(q - v) < .03] for k, v in at.items()}; k = max(near, key=lambda x: len(near[x]))
    if len(near[k]) < 3 or len(near[k]) <= len(at) / 2: return None, {}
    zero = float(np.median(near[k]))
    return round(zero, 3), {k: int(round((p - zero) * 1000)) for k, p in sure.items() if abs(at[k] - zero) > .05}
