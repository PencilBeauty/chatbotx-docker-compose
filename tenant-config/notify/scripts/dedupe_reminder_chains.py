import copy, json, subprocess, sys

BK = "/root/backup/20261220-telegram-fields/before-dedupe-reminder-chains.json"
CF = "11832000000000001"
GATE_NAME = "Đang có chuỗi nhắc?"
SIMPLE = {
    "11814194062680081": {"start": "11832000000400032", "last": "11832000000400061"},
    "11814194062680092": {"start": "11832000000400065", "last": "11832000000400094"},
}
HELP = {"vid": "11814194062680070", "spam": "11832000000300001", "tele": "11814194062680071", "last": "11832000000400028"}
nid = iter(str(i) for i in range(11832000000600001, 11832000000609999))


def new_id():
    return next(nid)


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


def edge(src, handle, tgt):
    return {"id": f"xy-edge__{src}{handle}-{tgt}{tgt}", "source": src, "target": tgt, "sourceHandle": handle, "targetHandle": tgt}


def gate_node(x, y):
    case, otherwise = new_id(), new_id()
    node = {"id": new_id(), "type": "condition", "position": {"x": x, "y": y},
            "data": {"name": GATE_NAME, "isStartNode": False,
                     "details": {"steps": [{"id": new_id(), "stepType": "condition", "otherwiseId": otherwise,
                                            "cases": [{"id": case, "operator": "and", "timezone": "Asia/Saigon",
                                                       "conditions": [{"field": "customField", "value": "", "operator": "isNotEmpty",
                                                                       "customFieldId": CF, "customFieldType": "shortText"}]}]}]}}}
    return node, case, otherwise


def node_by_id(flow, node_id):
    return next(n for n in flow["nodes"] if n["id"] == node_id)


def append_clear(flow, node_id):
    node_by_id(flow, node_id)["data"]["details"]["steps"].append(
        {"id": new_id(), "stepType": "clearCustomField", "inputFieldId": CF})


def renew_ids(value):
    if isinstance(value, dict):
        return {k: (new_id() if k == "id" else renew_ids(v)) for k, v in value.items()}
    if isinstance(value, list):
        return [renew_ids(v) for v in value]
    return value


backup = {vid: load(vid) for vid in [*SIMPLE, HELP["vid"]]}
if any(n["data"].get("name") == GATE_NAME for f in backup.values() for n in f["nodes"]):
    sys.exit("already applied")
json.dump(backup, open(BK, "w"), ensure_ascii=False)
print("backup ok")
flows = copy.deepcopy(backup)

for vid, cfg in SIMPLE.items():
    flow = flows[vid]
    start = node_by_id(flow, cfg["start"])
    start["data"]["isStartNode"] = False
    gate, _, otherwise = gate_node(start["position"]["x"] - 400, start["position"]["y"])
    gate["data"]["isStartNode"] = True
    flow["nodes"].insert(0, gate)
    flow["edges"].append(edge(gate["id"], otherwise, start["id"]))
    flow["start"] = gate["id"]
    append_clear(flow, cfg["last"])

flow = flows[HELP["vid"]]
tele = node_by_id(flow, HELP["tele"])
gate, case, otherwise = gate_node(tele["position"]["x"] - 400, tele["position"]["y"] + 300)
alert_only = renew_ids(tele)
alert_only["data"]["name"] = "Gửi Telegram (đã có chuỗi nhắc)"
alert_only["data"]["isStartNode"] = False
alert_only["data"]["details"]["steps"] = [s for s in alert_only["data"]["details"]["steps"] if s["stepType"] != "setCustomField"]
alert_only["position"] = {"x": tele["position"]["x"], "y": tele["position"]["y"] + 600}
flow["nodes"] += [gate, alert_only]
for e in flow["edges"]:
    if e["source"] == HELP["spam"] and e["target"] == HELP["tele"]:
        e.update(edge(HELP["spam"], e["sourceHandle"], gate["id"]))
flow["edges"] += [edge(gate["id"], otherwise, tele["id"]), edge(gate["id"], case, alert_only["id"])]
append_clear(flow, HELP["last"])

for vid, f in flows.items():
    psql(f'update "FlowVersion" set nodes={arr(f["nodes"])}, edges={arr(f["edges"])}, "startNodeId"={f["start"]}, "updatedAt"=now() where id={vid};')
    print(vid, "start", f["start"], "nodes", len(f["nodes"]), "edges", len(f["edges"]))
