"""The multitrack's own lead vocal as one more listener for word times — only when it sings our words.
Many sets carry the original English vocal; a song recorded in the church's language has a clean, separate voice in the right
language, and it is on the tracks' clock already (offset 0)."""
import os, subprocess

SHARE, LEAST = 0.5, 20   # a vocal that sings our text is heard on most words; a foreign one on a few by chance


def find(raw):
    """Lead vocal file among the tracks (no backing vocals, effects or full mix)."""
    import prep, trackfiles
    if not os.path.isdir(raw): return None
    fs = [f for f in sorted(os.listdir(raw)) if trackfiles.audio(f)]
    mix = [f for f in fs if any(w in f.lower() for w in ('mix', 'orig', 'master', 'full track'))]
    got = prep.singers([f for f in fs if f not in mix])
    return os.path.join(raw, got[0]) if got else None


def voice(path, rd):
    """Folder with vocals.wav made from that track, ready for ukear.cached."""
    os.makedirs(rd, exist_ok=True); w = os.path.join(rd, 'vocals.wav')
    if not os.path.exists(w): subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', path, '-ac', '1', '-ar', '16000', w], check=True)
    return rd


def same_words(ear, total, heard):
    """Does the voice sing our text: share of the words it was asked about that are heard."""
    if total < LEAST: return False
    return sum(p >= heard for p, _ in ear.values()) / total >= SHARE
