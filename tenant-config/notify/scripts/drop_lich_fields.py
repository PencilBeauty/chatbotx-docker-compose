import json, subprocess, sys

BK = "/root/backup/20261220-telegram-fields/"
TC = "/root/chatbot/tenant-config/"
FIELDS = ["11827887798071621", "11827887798071622", "11827887798071623", "11827887798071625"]
NAMES = {"lich_chi_nhanh", "lich_ngay_gio", "lich_dich_vu", "lich_ghi_chu"}
HANDBACK = "11798440420237900"
WHEN = {
    "f1945ab3-5f60-4035-9b44-20514ba2a943": "In this reply you called create_booking.",
    "4abaf7af-0afe-46b9-a24b-60aade709231": "In this reply you noted a request to change or cancel their booking (you called reschedule_booking or cancel_booking).",
}


def psql(sql):
    r = subprocess.run(["docker", "exec", "-i", "chatbotx-postgres-1", "sh", "-c",
                        "psql -U $POSTGRES_USER -d $POSTGRES_DB -At -v ON_ERROR_STOP=1"],
                       input=sql, capture_output=True, text=True)
    if r.returncode:
        sys.exit("SQL ERROR: " + r.stderr)
    return r.stdout


ids = ",".join(FIELDS)


def arr(v):
    return "(select array_agg(x order by o) from jsonb_array_elements($j$" + json.dumps(v, ensure_ascii=False) + "$j$::jsonb) with ordinality t(x,o))"


def drop_in_db():
    rules = json.loads(psql('select to_json("actionRules") from "AIAgent";'))
    handback = json.loads(psql(f'select to_json(nodes) from "FlowVersion" where id={HANDBACK};'))
    backup = {"actionRules": rules, "handbackNodes": handback,
              "customFields": psql(f'select json_agg(c) from "CustomField" c where id in ({ids});'),
              "values": psql(f'select json_agg(v) from "ContactCustomField" v where "customFieldId" in ({ids});')}
    json.dump(backup, open(BK + "before-drop-lich-fields.json", "w"), ensure_ascii=False)
    print("backup ok")

    for rule in rules:
        if rule["id"] in WHEN:
            rule["when"] = WHEN[rule["id"]]
            rule["actions"] = [a for a in rule["actions"] if a["type"] != "set_custom_field"]
    for node in handback:
        steps = node["data"]["details"].get("steps", [])
        node["data"]["details"]["steps"] = [s for s in steps if not (s.get("stepType") == "clearCustomField" and s.get("inputFieldId") in FIELDS)]

    psql(f'''begin;
    update "AIAgent" set "actionRules"={arr(rules)}, "updatedAt"=now();
    update "FlowVersion" set nodes={arr(handback)}, "updatedAt"=now() where id={HANDBACK};
    delete from "ContactCustomField" where "customFieldId" in ({ids});
    delete from "CustomField" where id in ({ids});
    commit;''')
    print("db ok")


def scrub(o):
    if isinstance(o, dict):
        if o.get("name") in NAMES or o.get("field") in NAMES:
            return None
        if o.get("id") in WHEN or (isinstance(o.get("when"), str) and "lich_ngay_gio" in o["when"]):
            o["when"] = WHEN["4abaf7af-0afe-46b9-a24b-60aade709231"] if "change or cancel" in o["when"] else WHEN["f1945ab3-5f60-4035-9b44-20514ba2a943"]
        return {k: v for k, v in ((k, scrub(v)) for k, v in o.items()) if v is not None}
    if isinstance(o, list):
        return [v for v in (scrub(v) for v in o) if v is not None and not (isinstance(v, str) and v in NAMES)]
    return o


if psql(f'select count(*) from "CustomField" where id in ({ids});').strip() == "0":
    print("db already done")
else:
    drop_in_db()

for rel in ["follow-up/follow-up.json", "pipeline/journey.json", "handback/handback.json"]:
    data = scrub(json.load(open(TC + rel)))
    with open(TC + rel, "w") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print("file ok", rel)
