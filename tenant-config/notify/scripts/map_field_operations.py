import json, subprocess, sys

BK = "/root/backup/20261220-telegram-fields/"

from chatbotx_codes import FieldOperationType

CODES = set(FieldOperationType.values())


def psql(sql):
    r = subprocess.run(["docker", "exec", "-i", "chatbotx-postgres-1", "sh", "-c",
                        "psql -U $POSTGRES_USER -d $POSTGRES_DB -At -v ON_ERROR_STOP=1"],
                       input=sql, capture_output=True, text=True)
    if r.returncode:
        sys.exit("SQL ERROR: " + r.stderr)
    return r.stdout


def arr(v):
    return "(select array_agg(x order by o) from jsonb_array_elements($j$" + json.dumps(v, ensure_ascii=False) + "$j$::jsonb) with ordinality t(x,o))"


def fix_steps(node):
    changed = 0
    for step in (node.get("data") or {}).get("details", {}).get("steps", []) or []:
        op = step.get("operation")
        if op is None or op in CODES:
            continue
        if op not in FieldOperationType:
            sys.exit(f"unknown operation {op!r} in node {node['id']}")
        step["operation"] = FieldOperationType[op]
        changed += 1
    return changed


rows = psql("""select json_build_object('id',id::text,'nodes',to_json(nodes)) from "FlowVersion" where nodes::text like '%operation%';""")
versions = [json.loads(line) for line in rows.splitlines() if line.strip()]

dirty = []
for v in versions:
    original = json.loads(json.dumps(v))
    n = sum(fix_steps(node) for node in v["nodes"])
    if n:
        dirty.append((v, original, n))

if not dirty:
    sys.exit("nothing to fix")

json.dump([o for _, o, _ in dirty], open(BK + "before-fix27.json", "w"), ensure_ascii=False)
print("backup ok", BK + "before-fix27.json")

for v, _, n in dirty:
    psql(f'update "FlowVersion" set nodes={arr(v["nodes"])}, "updatedAt"=now() where id={v["id"]};')
    print(v["id"], "operations fixed:", n)
