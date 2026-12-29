import copy, json, subprocess, sys

BK = "/root/backup/20261220-telegram-fields/"
HELP = "11814194062680070"
DATE = "11814194062680081"
SPAM_TAG = "11832000000200001"
IDS = iter(str(i) for i in range(11832000000300001, 11832000000300100))


def psql(sql):
    r = subprocess.run(["docker", "exec", "-i", "chatbotx-postgres-1", "sh", "-c",
                        "psql -U $POSTGRES_USER -d $POSTGRES_DB -At -v ON_ERROR_STOP=1"],
                       input=sql, capture_output=True, text=True)
    if r.returncode:
        sys.exit("SQL ERROR: " + r.stderr)
    return r.stdout


def load(vid):
    return json.loads(psql(f'select json_build_object(\'nodes\',to_json(nodes),\'edges\',to_json(edges),\'start\',"startNodeId"::text) from "FlowVersion" where id={vid};'))


def arr(v):
    return "(select array_agg(x order by o) from jsonb_array_elements($j$" + json.dumps(v, ensure_ascii=False) + "$j$::jsonb) with ordinality t(x,o))"


flow = load(HELP)
if any(n["data"].get("name") == "Không báo khách spam" for n in flow["nodes"]):
    sys.exit("already applied")
json.dump(flow, open(BK + "before-fix28.json", "w"), ensure_ascii=False)
print("backup ok")

template = next(n for n in load(DATE)["nodes"] if n["id"] == load(DATE)["start"])
old_start = next(n for n in flow["nodes"] if n["id"] == flow["start"])

node = copy.deepcopy(template)
node["id"] = next(IDS)
step = node["data"]["details"]["steps"][0]
step["id"] = next(IDS)
step["otherwiseId"] = next(IDS)
case = step["cases"][0]
case["id"] = next(IDS)
case["conditions"] = [{"field": "tags", "operator": "notIn", "value": [SPAM_TAG]}]
node["data"]["name"] = "Không báo khách spam"
node["data"]["isStartNode"] = True
if "position" in node and "position" in old_start:
    node["position"] = {"x": old_start["position"]["x"] - 400, "y": old_start["position"]["y"]}
old_start["data"]["isStartNode"] = False

flow["nodes"].insert(0, node)
flow["edges"].append({"id": f"xy-edge__{node['id']}{case['id']}-{old_start['id']}{old_start['id']}",
                      "source": node["id"], "target": old_start["id"],
                      "sourceHandle": case["id"], "targetHandle": old_start["id"]})

psql(f'update "FlowVersion" set nodes={arr(flow["nodes"])}, edges={arr(flow["edges"])}, "startNodeId"={node["id"]}, "updatedAt"=now() where id={HELP};')
print("start node", node["id"], "->", old_start["id"])
