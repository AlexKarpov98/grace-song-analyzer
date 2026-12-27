""""""


def place(n, delay_ms, sr=44100):
    """"""
    s = int(round(delay_ms / 1000 * sr))
    a, b = (0, s) if s >= 0 else (-s, 0)
    return a, b, max(0, n - a)


def layout(names, delays):
    """"""
    if not any(delays.values()): return None
    return {f: int(delays[f]) for f in names if f in delays}
