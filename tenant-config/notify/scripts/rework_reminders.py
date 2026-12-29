import json, subprocess, sys

from chatbotx_codes import FieldOperationType

BK = "/root/backup/20261220-telegram-fields/"
CF = "11832000000000001"
AN = "9137253664"
HOTLINE = "Dạ bên em đang hơi đông khách nên trả lời chậm ạ, anh/chị gọi hotline 0907 06 99 00 để tiệm hỗ trợ mình nhanh nhất nha 💕"
SCHEDULE = [(5, "remind"), (3, "hotline"), (7, "remind_an")]
FLOWS = {
    "11814194062680070": {"label": "🙋 Khách cần nhân viên", "tele": "11814194062680071",
                          "keep": ["11832000000300001", "11814194062680071", "11814194062680072"],
                          "anchors": [("11814194062680071", "11814194062680074"), ("11814194062680072", "11814194062680077")]},
    "11814194062680081": {"label": "📅 Khách mới đặt lịch", "tele": "11814194062680082", "keep": [], "anchors": []},
    "11814194062680092": {"label": "🔁 Khách xin đổi hoặc hủy lịch", "tele": "11814194062680093", "keep": [], "anchors": []},
}
nid = iter(str(i) for i in range(11832000000400001, 11832000000409999))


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


def start_node(x, y):
    return {"id": new_id(), "type": "performAction", "position": {"x": x, "y": y},
            "data": {"name": "Bắt đầu chờ nhân viên", "isStartNode": True,
                     "details": {"steps": [{"id": new_id(), "stepType": "setCustomField", "inputFieldId": CF,
                                            "operation": FieldOperationType["set"], "value": "1", "timezone": "Asia/Saigon"}]}}}


def wait_node(minutes, x, y):
    return {"id": new_id(), "type": "wait", "position": {"x": x, "y": y},
            "data": {"name": f"Chờ {minutes} phút (8h-23h)", "isStartNode": False,
                     "details": {"steps": [{"id": new_id(), "stepType": "wait", "delayType": "duration",
                                            "duration": minutes, "unit": "minutes", "interval": True,
                                            "startTime": "01:00:00", "endTime": "16:00:00"}]}}}


def cond_node(x, y):
    case = new_id()
    node = {"id": new_id(), "type": "condition", "position": {"x": x, "y": y},
            "data": {"name": "Nhân viên chưa trả lời?", "isStartNode": False,
                     "details": {"steps": [{"id": new_id(), "stepType": "condition", "otherwiseId": new_id(),
                                            "cases": [{"id": case, "operator": "and", "timezone": "Asia/Saigon",
                                                       "conditions": [{"field": "customField", "value": "", "operator": "isNotEmpty",
                                                                       "customFieldId": CF, "customFieldType": "shortText"}]}]}]}}}
    return node, case


def remind_node(url, label, mins, mention, x, y):
    text = (f"⏰ <b>Nhắc: chưa ai trả lời khách ({mins} phút)</b>\\n{label}\\n"
            "👤 {{full_name}} — {{user_channel}}\\n🔗 <a href=\\\"{{inbox_link}}\\\">Mở cuộc trò chuyện</a>")
    if mention:
        text += f"\\n🔔 <a href=\\\"tg://user?id={AN}\\\">Ân</a>"
    body = '{"chat_id": -5311361180, "text": "' + text + '", "disable_web_page_preview": true, "parse_mode": "HTML"}'
    return {"id": new_id(), "type": "performAction", "position": {"x": x, "y": y},
            "data": {"name": f"Nhắc Telegram {mins} phút", "isStartNode": False,
                     "details": {"steps": [{"id": new_id(), "url": url, "method": "POST", "headers": [], "mapping": [],
                                            "stepType": "callApi", "body": {"bodyType": "json", "jsonBody": body},
                                            "states": [{"id": new_id(), "stateType": "success"}, {"id": new_id(), "stateType": "error"}]}]}}}


def hotline_node(x, y):
    return {"id": new_id(), "type": "sendMessage", "position": {"x": x, "y": y},
            "data": {"name": "Nhắn khách gọi hotline", "isStartNode": False,
                     "details": {"steps": [{"id": new_id(), "text": HOTLINE, "buttons": [], "stepType": "sendText"}],
                                 "beforeStep": {"id": new_id(), "channel": "omnichannel", "stepType": "chooseChannel"},
                                 "quickReplies": [],
                                 "quickReplySettings": {"retry": {"id": new_id(), "target": None, "enabled": False, "message": "", "maxRetries": 3},
                                                        "followUp": {"id": new_id(), "unit": "days", "target": None, "enabled": False, "duration": 1}}}}}


backup = {vid: load(vid) for vid in FLOWS}
if any(n["data"].get("name") == "Bắt đầu chờ nhân viên" for n in backup["11814194062680081"]["nodes"]):
    sys.exit("already applied")
json.dump(backup, open(BK + "before-rework-reminders.json", "w"), ensure_ascii=False)
print("backup ok")

for vid, cfg in FLOWS.items():
    flow = backup[vid]
    tele = next(n for n in flow["nodes"] if n["id"] == cfg["tele"])
    url = next(s["url"] for s in tele["data"]["details"]["steps"] if s["stepType"] == "callApi")
    nodes = [n for n in flow["nodes"] if n["id"] in cfg["keep"]]
    kept = {n["id"] for n in nodes}
    edges = [e for e in flow["edges"] if e["source"] in kept and e["target"] in kept]
    start, prev = flow["start"], list(cfg["anchors"])
    x, y = 1947, 475
    if not nodes:
        first = start_node(x - 700, y)
        nodes.append(first)
        start, prev = first["id"], [(first["id"], first["id"])]
    elapsed = 0
    for mins, kind in SCHEDULE:
        elapsed += mins
        w = wait_node(mins, x, y)
        c, case = cond_node(x + 350, y)
        a = hotline_node(x + 700, y) if kind == "hotline" else remind_node(url, cfg["label"], elapsed, kind == "remind_an", x + 700, y)
        nodes += [w, c, a]
        edges += [edge(src, h, w["id"]) for src, h in prev]
        edges += [edge(w["id"], w["id"], c["id"]), edge(c["id"], case, a["id"])]
        prev = [(a["id"], a["data"]["details"]["steps"][0]["states"][0]["id"])] if kind != "hotline" else [(a["id"], a["id"])]
        y += 350
    psql(f'update "FlowVersion" set nodes={arr(nodes)}, edges={arr(edges)}, "startNodeId"={start}, "updatedAt"=now() where id={vid};')
    print(vid, "start", start, "nodes", len(nodes), "edges", len(edges))
