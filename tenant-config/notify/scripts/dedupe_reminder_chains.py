import copy, json, subprocess, sys

BK_DIR = "/root/backup/20261220-telegram-fields/"
BASE = BK_DIR + "before-dedupe-reminder-chains.json"
CF = "11832000000000001"
CHAIN = "11832000000000002"
WS = "11797743065898183"
GATE_NAME = "Đang có chuỗi nhắc?"
FLOWS = {
    "11814194062680081": {"start": "11832000000400032", "last": "11832000000400061",
                          "checks": ["11832000000400037", "11832000000400047", "11832000000400058"]},
    "11814194062680092": {"start": "11832000000400065", "last": "11832000000400094",
                          "checks": ["11832000000400070", "11832000000400080", "11832000000400091"]},
    "11814194062680070": {"spam": "11832000000300001", "tele": "11814194062680071", "last": "11832000000400028",
                          "checks": ["11832000000400004", "11832000000400014", "11832000000400025"]},
}
nid = iter(str(i) for i in range(11832000000700001, 11832000000709999))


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


def set_step(field):
    return {"id": new_id(), "stepType": "setCustomField", "inputFieldId": field, "operation": set_operation, "value": "1", "timezone": "Asia/Saigon"}


def clear_step(field):
    return {"id": new_id(), "stepType": "clearCustomField", "inputFieldId": field}


def action_node(name, steps, x, y):
    return {"id": new_id(), "type": "performAction", "position": {"x": x, "y": y},
            "data": {"name": name, "isStartNode": False, "details": {"steps": steps}}}


def gate_node(x, y):
    case, otherwise = new_id(), new_id()
    node = {"id": new_id(), "type": "condition", "position": {"x": x, "y": y},
            "data": {"name": GATE_NAME, "isStartNode": False,
                     "details": {"steps": [{"id": new_id(), "stepType": "condition", "otherwiseId": otherwise,
                                            "cases": [{"id": case, "operator": "and", "timezone": "Asia/Saigon",
                                                       "conditions": [{"field": "customField", "value": "", "operator": "isNotEmpty",
                                                                       "customFieldId": CHAIN, "customFieldType": "shortText"}]}]}]}}}
    return node, case, otherwise


def node_by_id(flow, node_id):
    return next(n for n in flow["nodes"] if n["id"] == node_id)


def steps_of(flow, node_id):
    return node_by_id(flow, node_id)["data"]["details"]["steps"]


def renew_ids(value):
    if isinstance(value, dict):
        return {k: (new_id() if k == "id" else renew_ids(v)) for k, v in value.items()}
    if isinstance(value, list):
        return [renew_ids(v) for v in value]
    return value


def end_on_staff_reply(flow, checks, x, y):
    done = action_node("Kết thúc chuỗi nhắc", [clear_step(CHAIN)], x, y)
    flow["nodes"].append(done)
    for check in checks:
        otherwise = steps_of(flow, check)[0]["otherwiseId"]
        flow["edges"].append(edge(check, otherwise, done["id"]))


set_operation = next(s for s in steps_of(json.load(open(BASE))["11814194062680081"], "11832000000400032") if s["stepType"] == "setCustomField")["operation"]
psql(f"""insert into "CustomField" (id, "createdAt", "updatedAt", name, type, description, "showInInbox", "workspaceId")
values ({CHAIN}, now(), now(), 'chuoi_nhac', 'shortText', 'Pencil: 1 = đang có chuỗi nhắc nhân viên chạy (chuỗi tự xóa khi kết thúc)', false, {WS})
on conflict (id) do nothing;""")
json.dump({vid: load(vid) for vid in FLOWS}, open(BK_DIR + "before-dedupe-reminder-chains-v2.json", "w"), ensure_ascii=False)
print("backup ok")
flows = copy.deepcopy(json.load(open(BASE)))

for vid in ["11814194062680081", "11814194062680092"]:
    cfg, flow = FLOWS[vid], flows[vid]
    start = node_by_id(flow, cfg["start"])
    start["data"]["isStartNode"] = False
    start["data"]["details"]["steps"].append(set_step(CHAIN))
    x, y = start["position"]["x"], start["position"]["y"]
    gate, case, otherwise = gate_node(x - 400, y)
    gate["data"]["isStartNode"] = True
    rewait = action_node("Chờ nhân viên (chuỗi đang chạy)", [set_step(CF)], x, y - 300)
    flow["nodes"] += [gate, rewait]
    flow["edges"] += [edge(gate["id"], otherwise, start["id"]), edge(gate["id"], case, rewait["id"])]
    flow["start"] = gate["id"]
    steps_of(flow, cfg["last"]).extend([clear_step(CF), clear_step(CHAIN)])
    end_on_staff_reply(flow, cfg["checks"], x + 2000, y - 300)

cfg, flow = FLOWS["11814194062680070"], flows["11814194062680070"]
tele = node_by_id(flow, cfg["tele"])
tele_steps = tele["data"]["details"]["steps"]
alert_only = renew_ids(tele)
alert_only["data"]["name"] = "Gửi Telegram (chuỗi đang chạy)"
alert_only["position"] = {"x": tele["position"]["x"], "y": tele["position"]["y"] + 600}
at = next(i for i, s in enumerate(tele_steps) if s["stepType"] == "setCustomField")
tele_steps.insert(at + 1, set_step(CHAIN))
gate, case, otherwise = gate_node(tele["position"]["x"] - 400, tele["position"]["y"] + 300)
flow["nodes"] += [gate, alert_only]
for e in flow["edges"]:
    if e["source"] == cfg["spam"] and e["target"] == cfg["tele"]:
        e.update(edge(cfg["spam"], e["sourceHandle"], gate["id"]))
flow["edges"] += [edge(gate["id"], otherwise, tele["id"]), edge(gate["id"], case, alert_only["id"])]
steps_of(flow, cfg["last"]).extend([clear_step(CF), clear_step(CHAIN)])
end_on_staff_reply(flow, cfg["checks"], tele["position"]["x"] + 2700, tele["position"]["y"] - 300)

for vid, f in flows.items():
    psql(f'update "FlowVersion" set nodes={arr(f["nodes"])}, edges={arr(f["edges"])}, "startNodeId"={f["start"]}, "updatedAt"=now() where id={vid};')
    print(vid, "start", f["start"], "nodes", len(f["nodes"]), "edges", len(f["edges"]))
