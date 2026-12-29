"""Stop the follow-up messages while staff handle the conversation.

The sequence "nhắn lại sau 24h" sends "còn muốn đặt lịch không" 2 and 20 hours after the guest
showed interest. Sequences do not look at the bot pause, so a guest a staff member was already
talking to (or one the bot had passed to staff) still got the reminder. This adds a condition to
the first step of both follow-up flows: the conversation is not transferred to a human
(botEnabled true, or the 24-hour pause is over). Staff replies and hand-offs pause the bot for
24 hours, which covers the whole follow-up window.
Idempotent. Run on the VPS from /root/chatbot: python3 tenant-config/follow-up/follow_up_skip_when_staff.py
"""
import json, subprocess, sys, time

FLOWS = ["11802560375875024", "11802568559928626"]  # Nhắn lại khách: lần 1, lần 2
NOT_WITH_STAFF = {"field": "conversationTransferredToHuman", "operator": "eq", "value": "false"}
BACKUP = f"/root/backup/flows-before-follow-up-staff-{time.strftime('%Y%m%d-%H%M%S')}.json"


def psql(sql):
    r = subprocess.run(["docker", "exec", "-i", "chatbotx-postgres-1", "sh", "-c",
                        "psql -U $POSTGRES_USER -d $POSTGRES_DB -At -v ON_ERROR_STOP=1"],
                       input=sql, capture_output=True, text=True)
    if r.returncode:
        sys.exit("SQL ERROR: " + r.stderr)
    return r.stdout


def arr(value):
    return "(select array_agg(x order by o) from jsonb_array_elements($j$" + json.dumps(value, ensure_ascii=False) + "$j$::jsonb) with ordinality t(x,o))"


versions = {f: psql(f'select "currentVersionId" from "Flow" where id={f};').strip() for f in FLOWS}
flows = {v: json.loads(psql(f'select to_json(nodes) from "FlowVersion" where id={v};')) for v in versions.values()}
json.dump(flows, open(BACKUP, "w"), ensure_ascii=False)
print("backup", BACKUP)

for vid, nodes in flows.items():
    start = next(n for n in nodes if n["data"].get("isStartNode"))
    assert start["type"] == "condition", (vid, start["type"])
    case = start["data"]["details"]["steps"][0]["cases"][0]
    if not any(c.get("field") == NOT_WITH_STAFF["field"] for c in case["conditions"]):
        case["conditions"].append(dict(NOT_WITH_STAFF))
    case["operator"] = "and"
    start["data"]["name"] = "Khách im và nhân viên không đang xử lý?"
    psql(f'update "FlowVersion" set nodes={arr(nodes)}, "updatedAt"=now() where id={vid};')
    print(vid, [c["field"] for c in case["conditions"]])
