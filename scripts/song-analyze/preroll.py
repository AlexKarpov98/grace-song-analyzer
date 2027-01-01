""""""
import json, os, re, subprocess, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import aligntracks as at  # noqa: E402

sid = int(sys.argv[1])
song = at.d1(f"SELECT title, json_extract(meta, '$.timing') t FROM resources WHERE id = {sid}")[0]
tr = at.d1(f"SELECT id, file_name, file_id, size FROM tg_audio WHERE song_id = {sid} AND channel = '-drive' AND caption = 'analyzer' ORDER BY id")
stems = [x for x in tr if not re.search(r'click|клік|guide|гід', x['file_name'], re.I)]
T = json.loads(song['t']); key = f'tg{stems[0]["id"]}'; tm = T[key]
assert tm.get('src') == 'analyzer' and tm.get('clock') == 'stems' and not tm.get('pre'), 'розмітка не аналізатора чи відлік уже додано'
bj = os.path.expanduser(f'~/.grace-analyzer/click-beats/{sid}.json'); B = json.load(open(bj))
assert B.get('ver') == 2 and B.get('bpm') and B.get('bpb'), 'потрібна рівна сітка (guidevoice.py)'
Tb = 60 / B['bpm']; P = round(B['bpb'] * Tb * 44100) / 44100; ns = round(P * 44100)
print(f'{sid} «{song["title"]}»: такт {P:.4f} с ({ns} відліків), доріжок {len(stems)}, ключ {key}', flush=True)
fo = f'{at.DRIVE}/{song["title"]} (аналізатор)'
d = os.path.join(os.environ.get('GRACE_WORK', os.path.expanduser('~/.grace-analyzer/work')), 'align', f'pre-{sid}'); os.makedirs(d, exist_ok=True)
json.dump({'timing': tm, 'beats': B, 'tracks': tr}, open(os.path.join(d, 'before.json'), 'w'), ensure_ascii=False)
dur = None
for x in stems:
    src, out = os.path.join(d, 'in-' + x['file_name']), os.path.join(d, x['file_name'])
    at.rcl(['backend', 'copyid', 'grace:', x['file_id'], src])
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', src, '-af', f'adelay={ns}S:all=1', '-b:a', '320k', out], check=True)
    at.rcl(['copyto', out, f'{fo}/{x["file_name"]}'])
    f = next(y for y in json.loads(at.rcl(['lsjson', fo], text=True).stdout) if y['Name'] == x['file_name'])
    at.d1(f"UPDATE tg_audio SET file_id = '{f['ID']}', size = {int(f['Size'])} WHERE id = {int(x['id'])}")
    dur = float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', out], capture_output=True, text=True).stdout)
    print(f'   {x["file_name"]}: {x["size"]} → {f["Size"]} байт, {"той самий файл" if f["ID"] == x["file_id"] else "новий файл"}', flush=True)
sh = lambda v: round(v + P, 2)
for k in ('m', 'ln', 'l', 'c'):
    for x in tm.get(k) or []: x[0] = sh(x[0])
tm['pre'] = round(P, 4); tm['at'] = time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime())
g = json.dumps(tm, ensure_ascii=False).replace("'", "''")
at.d1(f"UPDATE resources SET meta = json_set(meta, '$.timing.{key}', json('{g}')) WHERE id = {sid}")
b0 = B['beats'][0]
while b0 - Tb >= 0: b0 -= Tb
beats = [round(b0 + k * Tb, 4) for k in range(int((dur - 0.05 - b0) / Tb) + 1)]
d0 = B['down'][0] + P
while d0 - B['bpb'] * Tb >= 0: d0 -= B['bpb'] * Tb
down = [round(d0 + k * B['bpb'] * Tb, 4) for k in range(int((dur - 0.05 - d0) / (B['bpb'] * Tb)) + 1)]
json.dump({**B, 'beats': beats, 'down': down, 'pre': P}, open(bj, 'w'))
print(f'   розмітку й сітку зсунуто; довжина {dur:.2f} с → guidevoice.py --ids {sid} --len {dur:.3f} --click Classic --apply')
