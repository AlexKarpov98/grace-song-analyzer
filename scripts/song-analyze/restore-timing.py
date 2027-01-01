""""""
import json, subprocess, sys, tempfile

rows = {r['id']: r for r in json.load(open(sys.argv[1]))[0]['results']}
q = lambda v: "'" + v.replace("'", "''") + "'"
sql = []
for i in [int(x) for x in sys.argv[2].split(',')]:
    r = rows[i]
    sql.append(f"UPDATE resources SET body = {q(r['body'])}, meta = json_set(meta, '$.timing', json({q(r['t'] or '{}')})) WHERE id = {i};")
f = tempfile.NamedTemporaryFile('w', suffix='.sql', delete=False); f.write('\n'.join(sql)); f.close()
subprocess.run(['npx', 'wrangler', 'd1', 'execute', 'grace-db', '--remote', '--file', f.name], check=True, capture_output=True)
print('повернуто:', sys.argv[2])
