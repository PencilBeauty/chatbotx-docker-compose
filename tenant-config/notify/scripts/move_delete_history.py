import json, subprocess, sys
from pathlib import Path

BK = "/root/backup/20261220-telegram-fields/"
HELP = "11814194062680070"
HANDBACK = "11798440420237900"
ALERT_NODE = "11814194062680071"
IDS = iter(str(i) for i in range(11832000000500001, 11832000000500100))
REPO = Path(__file__).resolve().parents[2]


def psql(sql):
    r = subprocess.run(["docker", "exec", "-i", "chatbotx-postgres-1", "sh", "-c",
                        "psql -U $POSTGRES_USER -d $POSTGRES_DB -At -v ON_ERROR_STOP=1"],
                       input=sql, capture_output=True, text=True)
    if r.returncode:
        sys.exit("SQL ERROR: " + r.stderr)
    return r.stdout


def load(vid):
    return json.loads(psql(f'select json_build_object(\'nodes\',to_json(nodes),\'edges\',to_json(edges)) from "FlowVersion" where id={vid};'))


def arr(v):
    return "(select array_agg(x order by o) from jsonb_array_elements($j$" + json.dumps(v, ensure_ascii=False) + "$j$::jsonb) with ordinality t(x,o))"


def steps_of(flow, node_id):
    return next(n for n in flow["nodes"] if n["id"] == node_id)["data"]["details"]["steps"]


def move_in_db():
    help_flow, handback = load(HELP), load(HANDBACK)
    json.dump({"help": help_flow, "handback": handback}, open(BK + "before-move-delete-history.json", "w"), ensure_ascii=False)
    print("backup ok")

    alert_steps = steps_of(help_flow, ALERT_NODE)
    if not any(s["stepType"] == "aiDeleteMessageHistory" for s in alert_steps):
        alert_steps.insert(0, {
            "id": next(IDS),
            "states": [{"id": next(IDS), "stateType": "success"}, {"id": next(IDS), "stateType": "error"}],
            "provider": "openaiCompatible",
            "stepType": "aiDeleteMessageHistory",
        })
        psql(f'update "FlowVersion" set nodes={arr(help_flow["nodes"])}, "updatedAt"=now() where id={HELP};')
        print("handover flow: delete history added")

    for node in handback["nodes"]:
        steps = node["data"].get("details", {}).get("steps", [])
        kept = [s for s in steps if s["stepType"] != "aiDeleteMessageHistory"]
        if len(kept) != len(steps):
            node["data"]["details"]["steps"] = kept
            psql(f'update "FlowVersion" set nodes={arr(handback["nodes"])}, "updatedAt"=now() where id={HANDBACK};')
            print("handback flow: delete history removed")


def update_files():
    path = REPO / "handback/handback.json"
    doc = json.loads(path.read_text())
    doc["_purpose"] = ("When the bot is turned back on, the pending tags and the reminder flag come off, so the guest's "
                       "next request applies them again and alerts staff. History is not deleted here: the bot resumes "
                       "lazily on the guest's next message, so deleting now would drop that message and leave the AI "
                       "with an empty prompt. History is deleted at handover instead (notify/telegram.json, _history).")
    flow = doc["flows"][0]
    flow["name"] = "Mở lại trả lời tự động – gỡ thẻ chờ, dừng nhắc"
    flow["_note"] = "Already exists in the workspace: an empty Send Message start node, then Perform Action."
    flow["steps"] = [s for s in flow["steps"] if s["stepType"] != "aiDeleteMessageHistory"]
    for s in flow["steps"]:
        if s["stepType"] == "clearCustomField":
            s["fields"] = ["cho_nv"]
            s["_why"] = "Stops the staff reminder chain."
    doc["triggers"][0]["actions"][0]["flow"] = flow["name"]
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n")

    path = REPO / "notify/telegram.json"
    doc = json.loads(path.read_text())
    doc["_history"] = ("The 🙋 flow's alert node starts with Delete Message History, so the AI context restarts when the "
                       "bot hands over and the bot is already off. When it resumes, it sees the staff exchange and the "
                       "new message, not the state from before the handover. Applied by scripts/move_delete_history.py.")
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n")
    print("files updated")


if __name__ == "__main__":
    move_in_db()
    update_files()
