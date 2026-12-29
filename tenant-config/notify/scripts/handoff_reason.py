"""Put the reason for a handover in the 🙋 Telegram alert, and hand over in the same reply that asks.

ChatbotX passes the reason the AI gives to Connect user to Human only to analytics; flows cannot read it.
So the agent hands over through one AI action rule instead of that tool:
  1. set_custom_field ly_do_can_nv = the reason the AI writes (in the same tool call),
  2. transfer_to_human.
The actions run in order, so the field holds the reason before the transfer event starts the 🙋 flow,
which prints it as {{ly_do_can_nv}} (the field is also shown in the inbox).
The prompt (ai-agents/salon.json, v16) tells the agent to ask what staff need in the same reply that passes.

Run on the VPS from /root/chatbot:  python3 tenant-config/notify/scripts/handoff_reason.py
Backs up the agent, the 🙋 flow version and the field to /root/backup/ first. Safe to re-run.
"""
import json, subprocess, sys, datetime

AGENT = "11798094571102333"
WS = "11797743065898183"
CF = "11832000000800001"
CF_NAME = "ly_do_can_nv"
TPL_CF = "11832000000000001"  # cho_nv: copy type and folder
FLOW_VERSION = "11814194062680070"  # Báo nhân viên: cần hỗ trợ
RULE_ID = "7c1f3a52-9d4e-4b8a-a6f1-2e5d8c0b9a11"
SET_ID = "b3e8d2a4-5f61-4c7b-9e0a-1d2c3b4a5f60"
TRANSFER_ID = "e9a7c6b5-4d3e-4f2a-8b1c-0a9f8e7d6c5b"
CONNECT_TOOL = "sys:connect_user_to_human"
OLD_LINE = "— {{user_channel}}\\n"
NEW_LINE = "— {{user_channel}}\\n📌 <b>Lý do:</b> {{" + CF_NAME + "}}\\n"
PROMPT_FILE = "/root/chatbot/tenant-config/ai-agents/salon.json"

RULE = {
    "id": RULE_ID,
    "when": ("This reply handles a request on the Pass to staff list: you ask for the details staff need, or say you will check and get back to them. "
             "Value: why staff are needed, in Vietnamese, under 15 words, plain words without quotes or angle brackets, "
             "like: Bảo hành: móng bong sau 3 ngày / Hỏi giờ trống tối nay chi nhánh Q1 / Ảnh mẫu cần báo giá / "
             "Phàn nàn thái độ nhân viên / Khách muốn gặp nhân viên."),
    "actions": [
        {"id": SET_ID, "type": "set_custom_field", "customFieldId": CF},
        {"id": TRANSFER_ID, "type": "transfer_to_human"},
    ],
}


def psql(sql):
    r = subprocess.run(["docker", "exec", "-i", "chatbotx-postgres-1", "sh", "-c",
                        "psql -U $POSTGRES_USER -d $POSTGRES_DB -At -v ON_ERROR_STOP=1"],
                       input=sql, capture_output=True, text=True)
    if r.returncode:
        sys.exit("SQL ERROR: " + r.stderr)
    return r.stdout


def jsonb_array(items):
    body = json.dumps(items, ensure_ascii=False)
    return f"(select coalesce(array_agg(x order by o), '{{}}') from jsonb_array_elements($j${body}$j$::jsonb) with ordinality t(x,o))"


stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
backup = {
    "agent": json.loads(psql(f'select row_to_json(a) from "AIAgent" a where id={AGENT};')),
    "flowNodes": json.loads(psql(f'select to_json(nodes) from "FlowVersion" where id={FLOW_VERSION};')),
    "customField": psql(f'select row_to_json(c) from "CustomField" c where id={CF};').strip() or None,
}
path = f"/root/backup/before-handoff-reason-{stamp}.json"
open(path, "w").write(json.dumps(backup, ensure_ascii=False))
print("backup:", path)

# 1. Field ly_do_can_nv, shown in the inbox.
psql(f'''insert into "CustomField" (id,"createdAt","updatedAt",name,type,description,"folderId","showInInbox","workspaceId")
select {CF},now(),now(),'{CF_NAME}',type,'Pencil: lý do chatbot chuyển nhân viên (AI ghi khi chuyển, in trong thông báo 🙋)',"folderId",true,"workspaceId"
from "CustomField" where id={TPL_CF} on conflict (id) do nothing;''')

# 2. Agent: the rule replaces the Connect user to Human tool; prompt v16.
agent = backup["agent"]
rules = [r for r in (agent["actionRules"] or []) if r["id"] != RULE_ID] + [RULE]
tools = [t for t in agent["tools"] if t != CONNECT_TOOL]
prompt = json.load(open(PROMPT_FILE))["prompt"]
psql(f'''update "AIAgent" set "actionRules"={jsonb_array(rules)},
tools=array[{",".join("'" + t + "'" for t in tools)}]::text[],
prompt=$p${prompt}$p$, "updatedAt"=now() where id={AGENT};''')

# 3. 🙋 flow: add the reason line to both Telegram calls (first call and retry).
nodes = backup["flowNodes"]
changed = 0
for node in nodes:
    for step in node.get("data", {}).get("details", {}).get("steps", []):
        if step.get("stepType") == "callApi":
            body = step["body"]["jsonBody"]
            if CF_NAME not in body and OLD_LINE in body:
                step["body"]["jsonBody"] = body.replace(OLD_LINE, NEW_LINE, 1)
                changed += 1
psql(f'update "FlowVersion" set nodes={jsonb_array(nodes)} where id={FLOW_VERSION};')
print("telegram steps changed:", changed)
print("rules:", len(rules), "tools:", tools)
