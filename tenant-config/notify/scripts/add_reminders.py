import json, subprocess, sys, copy
from chatbotx_codes import FieldOperationType

BK = "/root/backup/20261220-telegram-fields/"
CF = "11832000000000001"
TPL_CF = "11827887798071622"
RECLAIM = "11798440420237900"
FLOWS = {
    "11814194062680070": {"tele": "11814194062680071", "retry": "11814194062680072",
                          "ok": ["11814194062680074", "11814194062680077"], "label": "🙋 Khách cần nhân viên"},
    "11814194062680081": {"tele": "11814194062680082", "retry": "11814194062680083",
                          "ok": ["11814194062680085", "11814194062680088"], "label": "📅 Khách mới đặt lịch"},
    "11814194062680092": {"tele": "11814194062680093", "retry": "11814194062680094",
                          "ok": ["11814194062680096", "11814194062680099"], "label": "🔁 Khách xin đổi hoặc hủy lịch"},
}
HOTLINE = "Dạ bên em đang hơi đông khách nên trả lời chậm ạ, anh/chị gọi hotline 0907 06 99 00 để tiệm hỗ trợ mình nhanh nhất nha 💕"
SCHEDULE = [(5, "remind"), (3, "hotline"), (2, "remind")] + [(5, "remind")] * 10


def psql(sql):
    r = subprocess.run(["docker", "exec", "-i", "chatbotx-postgres-1", "sh", "-c",
                        "psql -U $POSTGRES_USER -d $POSTGRES_DB -At -v ON_ERROR_STOP=1"],
                       input=sql, capture_output=True, text=True)
    if r.returncode:
        sys.exit("SQL ERROR: " + r.stderr)
    return r.stdout


def load(vid):
    out = psql(f'select json_build_object(\'nodes\',to_json(nodes),\'edges\',to_json(edges),\'start\',"startNodeId") from "FlowVersion" where id={vid};')
    return json.loads(out)


ids = [int(f"118320000000{n:05d}") for n in range(10, 99999)]
nid = iter(ids)


def new_id():
    return str(next(nid))


def edge(src, handle, tgt):
    return {"id": f"xy-edge__{src}{handle}-{tgt}{tgt}", "source": src, "target": tgt,
            "sourceHandle": handle, "targetHandle": tgt}


def wait_node(minutes, x, y):
    i = new_id()
    return {"id": i, "type": "wait", "position": {"x": x, "y": y},
            "data": {"name": f"Chờ {minutes} phút (8h-23h)", "isStartNode": False,
                     "details": {"steps": [{"id": new_id(), "stepType": "wait", "delayType": "duration",
                                            "duration": minutes, "unit": "minutes", "interval": True,
                                            "startTime": "01:00:00", "endTime": "16:00:00"}]}}}


def cond_node(x, y):
    i, case = new_id(), new_id()
    n = {"id": i, "type": "condition", "position": {"x": x, "y": y},
         "data": {"name": "Nhân viên chưa trả lời?", "isStartNode": False,
                  "details": {"steps": [{"id": new_id(), "stepType": "condition", "otherwiseId": new_id(),
                                         "cases": [{"id": case, "operator": "and", "timezone": "Asia/Saigon",
                                                    "conditions": [{"field": "customField", "value": "",
                                                                    "operator": "isNotEmpty", "customFieldId": CF,
                                                                    "customFieldType": "shortText"}]}]}]}}}
    return n, case


def remind_node(url, label, mins, x, y):
    text = (f"⏰ <b>Nhắc: chưa ai trả lời khách ({mins} phút)</b>\\n{label}\\n"
            "👤 {{full_name}} — {{user_channel}}\\n🔗 <a href=\\\"{{inbox_link}}\\\">Mở cuộc trò chuyện</a>")
    body = '{"chat_id": -5311361180, "text": "' + text + '", "disable_web_page_preview": true, "parse_mode": "HTML"}'
    i = new_id()
    return {"id": i, "type": "performAction", "position": {"x": x, "y": y},
            "data": {"name": f"Nhắc Telegram {mins} phút", "isStartNode": False,
                     "details": {"steps": [{"id": new_id(), "url": url, "method": "POST", "headers": [], "mapping": [],
                                            "stepType": "callApi", "body": {"bodyType": "json", "jsonBody": body},
                                            "states": [{"id": new_id(), "stateType": "success"},
                                                       {"id": new_id(), "stateType": "error"}]}]}}}


def hotline_node(x, y):
    i = new_id()
    return {"id": i, "type": "sendMessage", "position": {"x": x, "y": y},
            "data": {"name": "Nhắn khách gọi hotline", "isStartNode": False,
                     "details": {"steps": [{"id": new_id(), "text": HOTLINE, "buttons": [], "stepType": "sendText"}],
                                 "beforeStep": {"id": new_id(), "channel": "omnichannel", "stepType": "chooseChannel"},
                                 "quickReplies": [],
                                 "quickReplySettings": {"retry": {"id": new_id(), "target": None, "enabled": False, "message": "", "maxRetries": 3},
                                                        "followUp": {"id": new_id(), "unit": "days", "target": None, "enabled": False, "duration": 1}}}}}


def set_step():
    return {"id": new_id(), "stepType": "setCustomField", "inputFieldId": CF, "operation": FieldOperationType["set"],
            "value": "1", "timezone": "Asia/Saigon"}


def arr(v):
    return "(select array_agg(x order by o) from jsonb_array_elements($j$" + json.dumps(v, ensure_ascii=False) + "$j$::jsonb) with ordinality t(x,o))"


def save(vid, nodes, edges):
    psql(f'update "FlowVersion" set nodes={arr(nodes)}, edges={arr(edges)} where id={vid};')


backup = {vid: load(vid) for vid in list(FLOWS) + [RECLAIM]}
backup["customField"] = psql(f'select row_to_json(c) from "CustomField" c where id in ({CF},{TPL_CF});')
json.dump(backup, open(BK + "before-fix17.json", "w"), ensure_ascii=False)
print("backup ok")

if CF not in backup["customField"]:
    psql(f'''insert into "CustomField" (id,"createdAt","updatedAt",name,type,description,"folderId","showInInbox","workspaceId")
select {CF},now(),now(),'cho_nv',type,'Pencil: 1 = đang chờ nhân viên trả lời (trigger DB tự xóa khi nhân viên nhắn)',"folderId",false,"workspaceId" from "CustomField" where id={TPL_CF};''')
print("custom field ok")

psql(open("/root/chatbot/tenant-config/notify/reminder-trigger.sql").read())
print("trigger ok")

for vid, cfg in FLOWS.items():
    fv = copy.deepcopy(backup[vid])
    nodes, edges = fv["nodes"], fv["edges"]
    tele = next(n for n in nodes if n["id"] == cfg["tele"])
    url = tele["data"]["details"]["steps"][-1]["url"]
    for n in nodes:
        if n["id"] in (cfg["tele"], cfg["retry"]):
            steps = n["data"]["details"]["steps"]
            assert steps[0]["stepType"] != "setCustomField", "already applied"
            steps.insert(0, set_step())
    x, y = 1947, 475
    prev = [(cfg["tele"], h) for h in cfg["ok"][:1]] + [(cfg["retry"], cfg["ok"][1])]
    elapsed = 0
    for mins, kind in SCHEDULE:
        elapsed += mins
        w = wait_node(mins, x, y)
        c, case = cond_node(x + 350, y)
        a = remind_node(url, cfg["label"], elapsed, x + 700, y) if kind == "remind" else hotline_node(x + 700, y)
        nodes += [w, c, a]
        for src, h in prev:
            edges.append(edge(src, h, w["id"]))
        edges.append(edge(w["id"], w["id"], c["id"]))
        edges.append(edge(c["id"], case, a["id"]))
        if kind == "remind":
            ok = a["data"]["details"]["steps"][0]["states"][0]["id"]
            prev = [(a["id"], ok)]
        else:
            prev = [(a["id"], a["id"])]
        y += 350
    save(vid, nodes, edges)
    print(vid, "nodes", len(nodes), "edges", len(edges))

rc = copy.deepcopy(backup[RECLAIM])
for n in rc["nodes"]:
    if n["type"] == "performAction":
        st = n["data"]["details"]["steps"]
        if not any(s.get("inputFieldId") == CF for s in st):
            st.insert(0, {"id": new_id(), "stepType": "clearCustomField", "inputFieldId": CF})
save(RECLAIM, rc["nodes"], rc["edges"])
print("reclaim ok")
