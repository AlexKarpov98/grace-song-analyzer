""""""
import json, os, re, subprocess, sys, time
import slides as S

HERE = os.path.dirname(os.path.abspath(__file__))
BATCH = '2026-12-30T22:24:38.790Z'   # акорди 39 пісень звірив скрипт одним записом, не людина
FAINT = 0.04     # рядок жодного разу не почуто
HEARD = 0.05     # медіана оцінок рядків: на своїх словах 0,10–0,25, на чужих ≈ 0,01–0,03


def log(t): print(time.strftime('%H:%M:%S ') + t, flush=True)


def singers(files):
    """Де може бути оригінальний спів: сам вокал, тоді готовий мікс. Підспівки, ефекти й мінус — ні."""
    no = re.compile(r'\b(bgvs?|bv|back(ing)?|harmon\w*|choir|tenor|alto|soprano|fx|verb|delay|guide|cues?|click|minus|instrumental|no ?voc\w*)\b', re.I)
    lead = [f for f in files if re.search(r'\b(lead ?vo\w*|vocals?|vox|voc)\b', f, re.I) and not no.search(f)]
    mix = [f for f in files if re.search(r'full ?mix|\borig(inal)?\b|\bmaster\b|full ?track', f, re.I) and not no.search(f)]
    return [*sorted(lead, key=len)[:1], *sorted(mix, key=len)[:1]]


def chords(text, m, ln):
    """Акорди тексту в час: усередині рядка — за місцем над словами, без слів — порівну. ln — початки рядків [с, частина, рядок]."""
    out = []
    for k in range(len(m) - 1):
        (t0, si), t1 = m[k], m[k + 1][0]
        if not 0 <= si < len(text) or not text[si]['toks']: continue
        toks, n = text[si]['toks'], len(text[si]['lines'])
        rows = {}
        for t, s, li in ln:
            if s == si and t0 - 0.6 <= t < t1 - 0.2: rows.setdefault(li, t)
        have = [rows.get(i) for i in range(n)]
        for i in range(n):   # рядок без часу — порівну до наступного відомого
            if have[i] is None:
                a = have[i - 1] if i else t0; j = next((j for j in range(i + 1, n) if have[j] is not None), n)
                have[i] = a + ((have[j] if j < n else t1) - a) / (j - i + 1) if i else t0
        got, last = [], None
        for i, x in enumerate(toks):
            if x['li'] < 0: t = t0 + (t1 - t0) * i / len(toks)
            else:
                a = have[x['li']]; b = have[x['li'] + 1] if x['li'] + 1 < n else t1
                t = a + (min(b, a + 9) - a) * 0.9 * x['f']
            t = max(t, t0 if last is None else last + 0.2); last = t
            got.append([round(t, 2), x['ch'], i])
        out += [x for x in got if x[0] < t1]
    return sorted(out)


def vocal(files, d, load, text, m, emis, align):
    """Рядки за співом: який файл і якою мовою чути найкраще → (рядки, певність) або (None, 0)."""
    best = (None, 0.0)
    for f in singers(files):
        try: E, dur = emis(load(f))
        except Exception as ex: log(f'   {f}: не послухати ({str(ex)[:80]})'); continue
        for lang in ('sung', 'lines'):
            SL = [[x or '' for x in s[lang]] for s in text]
            if sum(bool(x) for s in SL for x in s) < 0.6 * max(1, sum(len(s['lines']) for s in text)): continue
            m1 = [list(x) for x in m]
            rows = S.fit(m1, SL, lambda t, a, b: align(t, a, b, E), dur)
            p = S.middle(rows)
            log(f'   спів на «{f}», {"оригінальні слова" if lang == "sung" else "наші слова"}: певність {p:.2f}')
            if p > best[1]: best = ((rows, m1), p)
        if best[1] >= S.MID: break
    return best if best[1] >= HEARD else (None, best[1])


def clear(rows, m):
    """"""
    top = {}
    for r in rows: top[(r['si'], r['li'])] = max(top.get((r['si'], r['li']), 0.0), r['p'])
    S.settle(rows, m)
    S.even(rows, m)
    by = {}
    for r in rows: by.setdefault(r['k'], []).append(r)
    faint = lambda r: not r.get('hum') and (r['t'] is None or top[(r['si'], r['li'])] < FAINT)
    for k, rs in by.items():
        ok = [(r['li'], r['t']) for r in rs if r['t'] is not None and not faint(r)]
        gaps = sorted((b[1] - a[1]) / (b[0] - a[0]) for a, b in zip(ok, ok[1:]) if b[0] > a[0] and b[1] > a[1])
        if not gaps: continue
        step = gaps[len(gaps) // 2]
        for r in rs:
            if not faint(r): continue
            a = next((x for x in reversed(ok) if x[0] < r['li']), None); b = next((x for x in ok if x[0] > r['li']), None)
            end = m[k + 1][0] - 0.5 if k + 1 < len(m) else None
            t = a[1] + (r['li'] - a[0]) * step if a else b[1] - (b[0] - r['li']) * step
            if a and b: t = min(t, a[1] + (b[1] - a[1]) * (r['li'] - a[0]) / (b[0] - a[0]))
            r.update(t=round(max(0.0, t if end is None else min(t, end)), 2), w=[])
    return rows


def same_parts(old, m):
    """Частка акордів старої розмітки, що й за новими мітками — у тій самій частині."""
    at = lambda M, t: next((si for x, si in reversed(M) if x <= t + 0.05), -1)
    c = [x[0] for x in old['c'] if x[1]]
    return sum(at(old['m'], t + 0.6) == at(m, t + 0.6) for t in c) / max(1, len(c))


def main(sid):
    import service as sv, falign, run, studio
    at = sv.at; at.ALL = True
    song = next(iter(at.candidates(need_video=False, ids=[sid])), None)
    row = at.d1(f"SELECT body, meta FROM resources WHERE id = {sid}")[0]
    body, meta = row['body'] or '', json.loads(row['meta'] or '{}')
    tm = meta.setdefault('timing', {}); old = tm.get('mt') or {}
    if not song: return 'немає треків пісні'
    if not body.strip(): return 'немає тексту пісні'
    if meta.get('ok') or meta.get('ready') or old.get('wa') or old.get('by'): return 'пісню вже розмітили — не змінюємо'
    d = os.path.join(at.WORK, f'prep-{sid}'); os.makedirs(d, exist_ok=True)
    fo = at.folder_of(song)
    if not fo: return 'немає теки на Диску'
    files = [f['Name'] for f in json.loads(at.rcl(['lsjson', f'{at.DRIVE}/{fo}'], text=True).stdout) if f['Name'].lower().endswith(('.mp3', '.wav', '.m4a'))]
    song['body'] = body
    g = studio.guide_timing(song, fo, files, d)
    f = os.path.join(d, 'text.json'); json.dump({'body': body, 'sub': meta.get('en_sub')}, open(f, 'w'))
    text = json.loads(subprocess.run(['node', os.path.join(HERE, 'prep.mjs'), f], check=True, capture_output=True, text=True).stdout)
    names = [x['name'] for x in text]
    if not g and len(old.get('m') or []) > 2 and [x[0] for x in old.get('s') or []] == names: g = {'m': old['m'], 's': old['s'], 'b': old.get('b')}   # без Guide — частини, що вже є
    if not g: return 'частини не розставити: у треках немає голосу Guide або його підказки не збіглись з частинами тексту'
    m, ln = [list(x) for x in g['m']], []

    def load(name):
        if not os.path.exists(os.path.join(d, name)): at.rcl(['copy', f'{at.DRIVE}/{fo}/{name}', d])
        rd = os.path.join(d, 'v-' + re.sub(r'\W+', '_', name)); os.makedirs(rd, exist_ok=True)
        v = os.path.join(rd, 'vocals.wav')
        if not os.path.exists(v):
            if singers([name]) and re.search(r'mix|orig|master|track', name, re.I): run.step('sep.py', run.fetch(os.path.join(d, name), rd), rd)
            else: subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', os.path.join(d, name), '-ac', '1', '-ar', '16000', v], check=True)
        return rd

    def emis(rd):
        E = falign.cached(rd); return E, E[0].shape[0] * E[1]

    got, p = vocal(files, d, load, text, m, emis, lambda t, a, b, E: falign.align(None, t, a, b, E))
    if got:
        rows, m = got; m, ln, _, _ = S.lines(clear(rows, m), m)
    now = time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime())
    tm['mt'] = {'m': m, 's': g['s'], 'at': now, 'src': 'analyzer', 'clock': 'stems', 'parts': 'guide', 'c': chords(text, m, ln), 'ct': 1, **({'ln': ln} if ln else {}), 'b': g['b'], 'prep': 1}
    # Акорди вже звірено зі звуком (чи поставила людина): частини на тих самих місцях — секунди акордів лишаємо; інші — номери акордів уже
    # не ті, тож нові (їх звірить chordfit), а правлене людиною не губимо — тоді не змінюємо нічого
    if old.get('c') and [x[0] for x in old.get('s') or []] == names:
        if same_parts(old, m) >= 0.9: tm['mt'].update({k: old[k] for k in ('c', 'ct', 'hc', 'ca', 'au') if k in old})
        elif (old.get('hc') or old.get('ca')) and old.get('ca') != BATCH: return 'акорди вже правили, а частини за треком інші — перевірте частини вручну'
        else: tm['mt']['prep'] = 2
    else: tm['mt']['prep'] = 2
    q = json.dumps(meta, ensure_ascii=False, separators=(',', ':')).replace("'", "''")
    at.d1(f"UPDATE resources SET meta = '{q}' WHERE id = {sid}")
    log(f'✓ записано: частин {sum(x[1] >= 0 for x in m)}, ' + (f'рядків {len(ln)}' if ln else 'рядки — після першого запису: оригінального співу в треках не чути'))
    return ''


if __name__ == '__main__':
    try: why = main(int(sys.argv[1]))
    except Exception as ex: why = f'помилка: {str(ex)[:200]}'
    if why: log('— ' + why); sys.exit(1)
