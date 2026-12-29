"""Reset the AI context in one place: the trigger "Chuyển nhân viên".

Every bot pause emits "conversation transferred to human": the bot's 🙋 hand-off, a staff reply
from the inbox and the manual pause. The trigger now also starts the flow "Làm mới ngữ cảnh: xóa
lịch sử AI", so the AI forgets the chat from before staff stepped in, whichever way they did.
History is deleted while the bot is off, never when it resumes: the bot resumes lazily on the
guest's next message, and deleting then drops that message (no reply, 25/12).
The 🙋 flow no longer deletes history itself (it did, via move_delete_history.py, now removed).
Idempotent. Run on the VPS from /root/chatbot: python3 tenant-config/handback/reset_context_on_handover.py
"""
import json, subprocess, sys, time
from pathlib import Path

TRIGGER = 11802580030301484          # Chuyển nhân viên
RESET_FLOW = "11843900000000001"     # Làm mới ngữ cảnh: xóa lịch sử AI
HELP_FLOW = 11814194062680068        # Báo nhân viên: cần hỗ trợ (🙋)
REPO = Path(__file__).resolve().parents[1]
BACKUP = f"/root/backup/before-reset-on-handover-{time.strftime('%Y%m%d-%H%M%S')}.json"


def psql(sql):
    r = subprocess.run(["docker", "exec", "-i", "chatbotx-postgres-1", "sh", "-c",
                        "psql -U $POSTGRES_USER -d $POSTGRES_DB -At -v ON_ERROR_STOP=1"],
                       input=sql, capture_output=True, text=True)
    if r.returncode:
        sys.exit("SQL ERROR: " + r.stderr)
    return r.stdout


def arr(v):
    return "(select array_agg(x order by o) from jsonb_array_elements($j$" + json.dumps(v, ensure_ascii=False) + "$j$::jsonb) with ordinality t(x,o))"


actions = json.loads(psql(f'select to_json(actions) from "Trigger" where id={TRIGGER};'))
help_version = psql(f'select "currentVersionId" from "Flow" where id={HELP_FLOW};').strip()
nodes = json.loads(psql(f'select to_json(nodes) from "FlowVersion" where id={help_version};'))
json.dump({"trigger_actions": actions, "help_version": help_version, "help_nodes": nodes}, open(BACKUP, "w"), ensure_ascii=False)
print("backup", BACKUP)

if not any(a.get("type") == "startAnotherFlow" and a.get("flowId") == RESET_FLOW for a in actions):
    actions.append({"type": "startAnotherFlow", "flowId": RESET_FLOW})
    psql(f'update "Trigger" set actions={arr(actions)}, "updatedAt"=now() where id={TRIGGER};')
print("trigger actions", [a["type"] for a in actions])

removed = 0
for node in nodes:
    steps = node["data"].get("details", {}).get("steps", [])
    kept = [s for s in steps if s.get("stepType") != "aiDeleteMessageHistory"]
    removed += len(steps) - len(kept)
    if steps:
        node["data"]["details"]["steps"] = kept
if removed:
    psql(f'update "FlowVersion" set nodes={arr(nodes)}, "updatedAt"=now() where id={help_version};')
print("🙋 flow: delete-history steps removed", removed)

path = REPO / "follow-up/follow-up.json"
doc = json.loads(path.read_text())
trig = next(t for t in doc["triggers"] if t["name"] == "Chuyển nhân viên")
if not any(a.get("type") == "Start Flow" for a in trig["actions"]):
    trig["actions"].append({"type": "Start Flow", "flow": "Làm mới ngữ cảnh: xóa lịch sử AI",
                            "_why": "one place resets the AI context for every pause (🙋, staff reply, manual); applied by handback/reset_context_on_handover.py"})
path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n")

path = REPO / "notify/telegram.json"
doc = json.loads(path.read_text())
doc["_history"] = ("The 🙋 flow does not delete history. The trigger \"Chuyển nhân viên\" (follow-up/follow-up.json) starts "
                   "\"Làm mới ngữ cảnh: xóa lịch sử AI\" on every pause, while the bot is off. See handback/reset_context_on_handover.py.")
path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n")

path = REPO / "handback/handback.json"
doc = json.loads(path.read_text())
doc["_purpose"] = doc["_purpose"].replace("History is deleted at handover instead (notify/telegram.json, _history).",
                                          "History is deleted at handover instead, by the trigger \"Chuyển nhân viên\" (handback/reset_context_on_handover.py).")
path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n")
print("files updated")
