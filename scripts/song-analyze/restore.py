#!/usr/bin/env python3
""""""
import json, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import aligntracks as at  # noqa: E402

sid = int(sys.argv[1]); hd = os.path.join(os.path.expanduser('~/.grace-analyzer/history'), str(sid))
files = sorted(os.listdir(hd)) if os.path.isdir(hd) else []
if len(sys.argv) < 3:
    for f in files:
        d = json.load(open(os.path.join(hd, f)))
        print(f, '·', ', '.join(f"{k}: {len((v or {}).get('ln') or [])} рядків" for k, v in (d.get('timing') or {}).items()))
    sys.exit(0)
d = json.load(open(os.path.join(hd, sys.argv[2])))
cur = at.d1(f"SELECT json_extract(meta, '$.timing') t FROM resources WHERE id = {sid}")
with open(os.path.join(hd, time.strftime('%Y-%m-%d_%H-%M-%S') + '-before-restore.json'), 'w') as f:
    json.dump({'id': sid, 'at': time.strftime('%Y-%m-%dT%H:%M:%S'), 'timing': json.loads(cur[0]['t'] or '{}')}, f, ensure_ascii=False)
q = json.dumps(d['timing'], ensure_ascii=False).replace("'", "''")
at.d1(f"UPDATE resources SET meta = json_set(meta, '$.timing', json('{q}')) WHERE id = {sid}")
print('повернуто', sys.argv[2])
