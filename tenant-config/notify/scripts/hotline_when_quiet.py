"""Send the hotline message only while the guest is waiting.

The reminder flows sent the hotline message 8 minutes after the tag whenever no staff had replied,
even while the guest was still chatting with the bot, so "slow to reply" landed between replies.
This adds a second condition to the step before the hotline message (the guest's last message is
more than 3 minutes old) and rewords the message so it is true in every flow that uses it.
Run on the VPS from /root/chatbot: python3 tenant-config/notify/scripts/hotline_when_quiet.py
"""
import json, os, subprocess, sys, time

VERSIONS = ["11814194062680070", "11814194062680081", "11814194062680092"]
HOTLINE_NODE = "Nhắn khách gọi hotline"
QUIET_MINUTES = "3"
HOTLINE = "Dạ tiệm phản hồi mình hơi lâu, em xin lỗi ạ. Anh/chị cần gấp thì gọi hotline 0907 06 99 00 để tiệm hỗ trợ nhanh nhất nha 💕"
QUIET = {"field": "lastInteractionMinutesAgo", "operator": "gt", "value": QUIET_MINUTES}
BACKUP = f"/root/backup/flows-before-hotline-quiet-{time.strftime('%Y%m%d-%H%M%S')}.json"


def psql(sql):
    r = subprocess.run(["docker", "exec", "-i", "chatbotx-postgres-1", "sh", "-c",
                        "psql -U $POSTGRES_USER -d $POSTGRES_DB -At -v ON_ERROR_STOP=1"],
                       input=sql, capture_output=True, text=True)
    if r.returncode:
        sys.exit("SQL ERROR: " + r.stderr)
    return r.stdout


def load(vid):
    return json.loads(psql(f'select json_build_object(\'nodes\',to_json(nodes),\'edges\',to_json(edges)) from "FlowVersion" where id={vid};'))


def arr(value):
    return "(select array_agg(x order by o) from jsonb_array_elements($j$" + json.dumps(value, ensure_ascii=False) + "$j$::jsonb) with ordinality t(x,o))"


flows = {vid: load(vid) for vid in VERSIONS}
json.dump(flows, open(BACKUP, "w"), ensure_ascii=False)
print("backup", BACKUP)

for vid, flow in flows.items():
    nodes = flow["nodes"]
    hotline = next(n for n in nodes if n["data"].get("name") == HOTLINE_NODE)
    edge = next(e for e in flow["edges"] if e["target"] == hotline["id"])
    cond = next(n for n in nodes if n["id"] == edge["source"])
    case = next(c for c in cond["data"]["details"]["steps"][0]["cases"] if c["id"] == edge["sourceHandle"])
    if not any(c.get("field") == QUIET["field"] for c in case["conditions"]):
        case["conditions"].append(dict(QUIET))
    case["operator"] = "and"
    cond["data"]["name"] = "Nhân viên chưa trả lời và khách đang chờ?"
    hotline["data"]["details"]["steps"][0]["text"] = HOTLINE
    psql(f'update "FlowVersion" set nodes={arr(nodes)}, "updatedAt"=now() where id={vid};')
    print(vid, "conditions", len(case["conditions"]))
