"""Tag "Đã liên hệ tiệm": the guest booked another way (called, came in), is at the
salon or just had their visit. The bot adds it through an AI action rule; its trigger
stops the follow-up sequence and moves the journey card to "Đã đặt lịch", so the
guest gets no "còn muốn đặt lịch không" message (SCRUM-408, R33).

Idempotent: re-running changes nothing once everything exists.
Run on the VPS: python3 tenant-config/follow-up/contacted_salon.py
"""
import json, subprocess, sys, uuid

WORKSPACE = 11797743065898183
AGENT = 11798094571102333
TAG = 11832000000300001          # hand-picked id in a past range, like notify/scripts
TRIGGER = 11832000000300002
CONDITION = 11832000000300003
NAME = "Đã liên hệ tiệm"
FOLLOW_UP_SEQUENCE = "11802570819544473"
PIPELINE = "11805657887074016"
STAGE_BOOKED = "11805658394781456"  # Đã đặt lịch
RULE_WHEN = ("The guest says they already booked another way (called or came in), "
             "are at the salon now, or just had their visit.")


def psql(sql):
    r = subprocess.run(["docker", "exec", "-i", "chatbotx-postgres-1", "sh", "-c",
                        "psql -U $POSTGRES_USER -d $POSTGRES_DB -At -v ON_ERROR_STOP=1"],
                       input=sql, capture_output=True, text=True)
    if r.returncode:
        sys.exit("SQL ERROR: " + r.stderr)
    return r.stdout.strip()


def lit(s):
    return "$q$" + s + "$q$"


def arr(v):
    return ("(select array_agg(x order by o) from jsonb_array_elements("
            + lit(json.dumps(v, ensure_ascii=False)) + "::jsonb) with ordinality t(x,o))")


actions = [
    {"type": "removeSequence", "sequenceIds": [FOLLOW_UP_SEQUENCE]},
    {"type": "pipeline", "action": "moveToStage", "stageId": STAGE_BOOKED, "pipelineId": PIPELINE},
]
actions_sql = "array[" + ",".join(lit(json.dumps(a, ensure_ascii=False)) + "::jsonb" for a in actions) + "]"

rules = json.loads(psql(f'select to_json("actionRules") from "AIAgent" where id={AGENT};'))
has_rule = any(a.get("tagId") == str(TAG) for r in rules for a in r.get("actions", []))
if not has_rule:
    rules.append({"id": str(uuid.uuid4()), "when": RULE_WHEN,
                  "actions": [{"id": str(uuid.uuid4()), "type": "add_tag", "tagId": str(TAG)}]})

psql(f"""
begin;
insert into "Tag" (id, name, "workspaceId") values ({TAG}, {lit(NAME)}, {WORKSPACE})
  on conflict (id) do nothing;
insert into "Trigger" (id, name, active, actions, "workspaceId")
  values ({TRIGGER}, {lit(NAME)}, true, {actions_sql}, {WORKSPACE})
  on conflict (id) do nothing;
insert into "Condition" (id, "triggerId", type, "sourceId")
  values ({CONDITION}, {TRIGGER}, 'tagApplied', '{TAG}')
  on conflict (id) do nothing;
update "AIAgent" set "actionRules"={arr(rules)}, "updatedAt"=now()
  where id={AGENT} and not {str(has_rule).lower()};
commit;
""")

print(psql(f'select name from "Tag" where id={TAG};'))
print(psql(f'select name, active, actions::text from "Trigger" where id={TRIGGER};'))
print(psql(f'select type, "sourceId" from "Condition" where id={CONDITION};'))
print(psql(f'select jsonb_array_length(to_jsonb("actionRules")) from "AIAgent" where id={AGENT};'))
