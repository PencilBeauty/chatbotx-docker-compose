"""Rename the 📅 alert title "Khách mới đặt lịch" to "Lịch hẹn mới" in the ⏰ reminders of the flow
"Báo nhân viên: chờ chốt lịch". erp-mcp 1.20.0 adds a line "⭐ Khách cũ" / "🆕 Khách mới" to the 📅 alert,
so the old title read as a contradiction next to "Khách cũ".

Run on the VPS from /root/chatbot:  python3 tenant-config/notify/scripts/rename_booking_title.py
Backs up the flow version first. Safe to re-run.
"""
import json, subprocess, sys, datetime

OLD, NEW = "Khách mới đặt lịch", "Lịch hẹn mới"


def psql(sql):
    r = subprocess.run(["docker", "exec", "-i", "chatbotx-postgres-1", "sh", "-c",
                        "psql -U $POSTGRES_USER -d $POSTGRES_DB -At -v ON_ERROR_STOP=1"],
                       input=sql, capture_output=True, text=True)
    if r.returncode:
        sys.exit("SQL ERROR: " + r.stderr)
    return r.stdout


version = psql('select f."currentVersionId" from "Flow" f where f."workspaceId"=11797743065898183 '
               "and f.name='Báo nhân viên: chờ chốt lịch';").strip()
nodes = json.loads(psql(f'select to_json(nodes) from "FlowVersion" where id={version};'))
path = f"/root/backup/before-rename-booking-title-{datetime.datetime.now():%Y%m%d-%H%M%S}.json"
open(path, "w").write(json.dumps(nodes, ensure_ascii=False))
print("backup:", path)
changed = 0
for node in nodes:
    for step in node.get("data", {}).get("details", {}).get("steps", []):
        body = step.get("body", {}).get("jsonBody", "")
        if OLD in body:
            step["body"]["jsonBody"] = body.replace(OLD, NEW)
            changed += 1
items = json.dumps(nodes, ensure_ascii=False)
psql(f'update "FlowVersion" set nodes=(select array_agg(x order by o) from jsonb_array_elements($j${items}$j$::jsonb) '
     f'with ordinality t(x,o)) where id={version};')
print("steps changed:", changed)
