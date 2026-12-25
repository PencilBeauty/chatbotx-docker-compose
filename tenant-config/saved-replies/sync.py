import json, subprocess, sys, os, time

WORKSPACE = "11797743065898183"
HERE = os.path.dirname(os.path.abspath(__file__))
BACKUP = "/root/backup/saved-replies-" + time.strftime("%Y%m%d-%H%M%S") + ".json"


def psql(sql):
    r = subprocess.run(["docker", "exec", "-i", "chatbotx-postgres-1", "sh", "-c",
                        "psql -U $POSTGRES_USER -d $POSTGRES_DB -At -v ON_ERROR_STOP=1"],
                       input=sql, capture_output=True, text=True)
    if r.returncode:
        sys.exit("SQL ERROR: " + r.stderr)
    return r.stdout


def lit(s):
    return "$sr$" + s + "$sr$"


replies = json.load(open(os.path.join(HERE, "saved-replies.json")))["replies"]
current = psql(f'select coalesce(json_agg(r),\'[]\') from "SavedReply" r where "workspaceId"={WORKSPACE};')
open(BACKUP, "w").write(current)
current = {r["shortcut"]: r for r in json.loads(current)}
wanted = {r["shortcut"] for r in replies}
sql = ["begin;"]
for r in replies:
    if r["shortcut"] in current:
        sql.append(f'update "SavedReply" set text={lit(r["text"])}, "updatedAt"=now() where id={current[r["shortcut"]]["id"]} and text is distinct from {lit(r["text"])};')
    else:
        sql.append(f'insert into "SavedReply"(id,"createdAt","updatedAt",shortcut,text,"workspaceId") '
                   f'values ((select coalesce(max(id),11832000000100000)+1 from "SavedReply"),now(),now(),{lit(r["shortcut"])},{lit(r["text"])},{WORKSPACE});')
for s, r in current.items():
    if s not in wanted:
        sql.append(f'delete from "SavedReply" where id={r["id"]};')
        print("delete", s)
sql.append("commit;")
psql("\n".join(sql))
print("backup", BACKUP)
print(psql(f'select shortcut||\' \'||length(text) from "SavedReply" where "workspaceId"={WORKSPACE} order by id;'))
