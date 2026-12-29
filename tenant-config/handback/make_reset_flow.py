"""Create flow "Làm mới ngữ cảnh: xóa lịch sử AI" (one Delete Message History step) by copying
the old handback version that still held that step, with fresh ids. Run on the VPS."""
import json, subprocess, itertools

WS = 11797743065898183
SRC_VERSION = 11798437914239791
FLOW_ID, VERSION_ID = 11843900000000001, 11843900000000002
NAME = "Làm mới ngữ cảnh: xóa lịch sử AI"
ids = itertools.count(11843900000000010)


def psql(sql):
    r = subprocess.run(["docker", "exec", "-i", "chatbotx-postgres-1", "sh", "-c",
                        'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -At -v ON_ERROR_STOP=1'],
                       input=sql, capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(r.stderr)
    return r.stdout.strip()


src = json.loads(psql(f'select json_build_object(\'nodes\',to_json(nodes),\'edges\',to_json(edges),\'start\',"startNodeId"::text) from "FlowVersion" where id={SRC_VERSION};'))
remap = {}
def new_id(old):
    remap[str(old)] = str(next(ids))
    return remap[str(old)]

nodes = []
for n in src["nodes"]:
    n = json.loads(json.dumps(n))
    n["id"] = new_id(n["id"])
    steps = n.get("data", {}).get("details", {}).get("steps", [])
    if any(s.get("stepType") == "removeContactTag" for s in steps):
        steps[:] = [s for s in steps if s.get("stepType") != "removeContactTag"]
        n["data"]["name"] = "Xóa lịch sử AI"
    for s in steps:
        s["id"] = new_id(s["id"])
        for st in s.get("states", []) or []:
            st["id"] = new_id(st["id"])
    nodes.append(n)
edges = []
for e in src["edges"]:
    e = json.loads(json.dumps(e))
    e["id"] = new_id(e["id"])
    for k in ("source", "target", "sourceHandle", "targetHandle"):
        if e.get(k) is not None and str(e[k]) in remap:
            e[k] = remap[str(e[k])]
    edges.append(e)
start = remap[src["start"]]
assert [s["stepType"] for n in nodes for s in n.get("data", {}).get("details", {}).get("steps", [])].count("aiDeleteMessageHistory") == 1

q = lambda o: "'" + json.dumps(o, ensure_ascii=False).replace("'", "''") + "'::jsonb"
arr = lambda xs: "ARRAY[" + ",".join(q(x) for x in xs) + "]::jsonb[]"
print(psql(f"""begin;
insert into "Flow"(id,"createdAt","updatedAt",name,active,"enableInInbox","currentVersionId","workspaceId")
 values({FLOW_ID},now(),now(),'{NAME}',true,true,null,{WS});
insert into "FlowVersion"(id,"createdAt","updatedAt","workspaceId","flowId",nodes,edges,"isDraft","isLatest","startNodeId")
 values({VERSION_ID},now(),now(),{WS},{FLOW_ID},{arr(nodes)},{arr(edges)},false,true,{start});
update "Flow" set "currentVersionId"={VERSION_ID} where id={FLOW_ID};
commit;
select name, "currentVersionId" from "Flow" where id={FLOW_ID};"""))
json.dump({"_purpose": "Staff send this flow from the inbox (Send Flow) to clear the AI's conversation context when the bot keeps following an old topic. The inbox keeps every message; the AI only stops reading what came before. Created by make_reset_flow.py from the old handback version.",
           "name": NAME, "steps": [{"step": "Perform Action", "stepType": "aiDeleteMessageHistory"}]},
          open("/root/chatbot/tenant-config/handback/reset-context.json", "w"), ensure_ascii=False, indent=2)
