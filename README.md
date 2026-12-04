# Anchor AI backend v2: build spec

The compact version of `anchor-ai-backend-v2-architecture.md` (revision 7). Same backend, same database. Build from this file. The full plan holds the diagrams, the reasoning, the assumption register (its section 1) and a tested reference implementation; open it only if something here is unclear.

Stack: Python 3.13, FastAPI, uvicorn, psycopg 3 with `psycopg_pool`, the `openai` SDK, Pydantic v2, Postgres. Dev: pytest. No other dependency. Target size: about 510 lines of Python in 11 files. The layout is flat on purpose: one file per job, no `routers/`, `services/` or `agents/` folders.

## 1. What it does

1. ServiceNow emails a mailbox. The first email for an incident number creates the incident by fixed rules (no model). It starts in `assessing`.
2. The assessment agent decides reportable or not. The drafting agent then drafts every incident, reportable or not. Then two paths, both 1LOD then 2LOD. Not reportable: each reviewer approves or overrides the decision; no redraft, no send-back. Reportable: they review the draft, with redraft and send-back. An override moves an incident to the reportable path, a rejection to the other. When 2LOD approves, the incident is `closed`: handed to Reg Relations if reportable, filed as not reportable otherwise.
3. A later email never changes the incident. Its changes wait in `pending`, visible to everyone, until a permitted role accepts or dismisses them.
4. Details can be edited any time before closing. Nothing is re-assessed unless someone asks.

**Built to change.** Every business assumption is a line in `backend/policy.py`, tagged with its id (A1 to A18) from the full plan's section 1. No other file names a role, a field list or a rule switch.

## 2. Database (`backend/schema.sql`, applied at startup)

```sql
SELECT pg_advisory_xact_lock(2026);  -- replicas apply the schema one at a time

CREATE TABLE IF NOT EXISTS incidents (
  number     text PRIMARY KEY,
  status     text NOT NULL DEFAULT 'assessing' CHECK (status IN ('assessing', 'drafting', 'lod1', 'lod2', 'closed')),
  reportable boolean,                      -- NULL until assessed
  details    jsonb NOT NULL,               -- the incident's fields; after creation only a person changes it
  servicenow jsonb NOT NULL DEFAULT '{}',  -- the fields as ServiceNow last emailed them
  pending    jsonb NOT NULL DEFAULT '{}',  -- emailed changes waiting for a person
  assessment jsonb,                        -- models.Assessment, optionally plus "rule"; or only {"rule": ...}
  draft      jsonb,                        -- the notification template: 6 prose fields and 7 facts
  comments   jsonb NOT NULL DEFAULT '[]',  -- [{id, role, text, anchor, resolved, at}]
  error      text,                         -- set when an agent step failed
  claimed_at timestamptz,                  -- a worker's lease; any change to the incident clears it
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS incidents_open ON incidents (created_at) WHERE status <> 'closed';

CREATE TABLE IF NOT EXISTS events (        -- insert only: audit trail, activity log, draft history
  id     bigserial PRIMARY KEY,
  number text NOT NULL REFERENCES incidents,
  at     timestamptz NOT NULL DEFAULT now(),
  role   text NOT NULL,                    -- mimt | lod1 | lod2 | agent | servicenow
  action text NOT NULL,
  data   jsonb NOT NULL                    -- the columns this action set, plus an optional note
);
CREATE INDEX IF NOT EXISTS events_number ON events (number, id);
CREATE INDEX IF NOT EXISTS events_closed ON events (at) WHERE data->>'status' = 'closed';

CREATE TABLE IF NOT EXISTS apps (code text PRIMARY KEY, name text NOT NULL, data jsonb NOT NULL);  -- CUSO catalogue, read-only
```

## 3. Files

| File | Contains |
|---|---|
| `main.py` | starts uvicorn on `backend.api:app` |
| `backend/policy.py` | every business assumption (section 4) |
| `backend/models.py` | `Role`, `Details`, `NewIncident`, `Criterion`, `Assessment`, `Prose` |
| `backend/workflow.py` | `NEXT`, `FIRST`, `decide(inc, role, action, body) -> dict`, `emailed(inc, fields) -> dict`. Pure: no DB, no model |
| `backend/db.py` | `pool`, `init()`, `query(sql, *args) -> list[dict]`, `create(number, role, details, servicenow) -> dict \| None`, `change(number, role, action, decide, note=None) -> dict \| None` |
| `backend/llm.py` | `ask(prompt, inputs, schema) -> (parsed, by)` |
| `backend/agents.py` | `assess(inc)`, `draft(inc)`, `STEPS`, `work()` |
| `backend/intake.py` | `parse(subject, body)`, `ingest(subject, body)`, `collect()`, `poll()` |
| `backend/mailbox.py` | `unread() -> [(id, subject, body)]` oldest first, plain-text body; `mark_read(id)`. Written once RBC says how the mailbox is read (Graph or IMAP) |
| `backend/leanix.py` | `lookup(code) -> dict \| None`. Port from the old LeanIX service: PingFederate token, then LeanIX token, then one GraphQL query by upper-cased external id. No token cache |
| `backend/api.py` | 5 routes, no business rules |
| `backend/evaluate.py` | `run(cases) -> float`, and a command-line entry (section 9) |
| `backend/prompts/assessment.md`, `drafting.md` | system prompts, carried over from the old repo (section 9) |
| `tests/test_workflow.py`, `tests/test_end_to_end.py` | section 10 |

Each part meets the rest at the functions listed, so any part can be replaced alone.

Where to change what: who may act, the review chain, fields, labels, rule switches → `policy.py`. What an action requires or does → its `case` in `decide`. The model → `LLM_MODEL`. What the AI is told → `prompts/*.md` and the `Prose` descriptions. How an email is read → `intake.parse`. A new agent step → a function and an entry in `agents.STEPS`. Environment, each read in the module that uses it: `DATABASE_URL`, `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL`, mailbox and LeanIX variables, `WORKERS` (default 2), `INTAKE` (default 1). No `.env` loader.

## 4. `policy.py` and models

`policy.py` holds only data and two tiny pure functions. Tag each line with its id.

| Name | Value | Id |
|---|---|---|
| `ROLES` | `("mimt", "lod1", "lod2")`. No auth yet: the role comes from the `X-Role` header. Mark it `# shortcut` | |
| `REVIEW_CHAIN` | `("lod1", "lod2")`; `REVIEWERS = set(REVIEW_CHAIN)` | A1 |
| `WHO` | action → set of roles: `create`, `edit`, `accept`, `dismiss`, `reassess` → `{mimt}`; `approve`, `edit_draft`, `override`, `reject`, `comment`, `edit_comment`, `delete_comment`, `resolve`, `reopen` → `REVIEWERS`; `redraft` → `{lod1}`; `return` → `{lod2}`; `retry` → all roles | A2 to A9 |
| `MUST_HOLD` | `{approve, edit_draft, override, redraft, return}`: the role must also equal `status` | A6 |
| `PENDING_BLOCKS_APPROVAL` | `True` | A10 |
| `FIELDS` | field → is it a must. Must: `incident_title, incident_type, priority, incident_impact_start_time, legal_entity, location, impacted_applications, incident_description, incident_status, business_impact, incident_manager`. Not must: `change_in_priority_and_details, incident_created_time, impact_duration, incident_closed_time, change_related, resolving_group, root_cause`. With the incident number these are Sparsha's 19 | A11 |
| `EXTRA_FIELDS` | `management_actions, pir, incident_executive_lead_name, incident_executive_lead_contact` | A12 |
| `LABELS` | email label (lower case) → field. A guess until real emails arrive; mark it `# shortcut`. Start with: short description → `incident_title`, type → `incident_type`, state → `incident_status`, impact start → `incident_impact_start_time`, priority change → `change_in_priority_and_details`, created → `incident_created_time`, closed → `incident_closed_time`, description → `incident_description`, executive lead → `incident_executive_lead_name`, executive lead contact → `incident_executive_lead_contact`, and each other field under its own name with spaces for underscores | A13 |
| `LOCATION_RULE` | `True`; `REPORTABLE_LOCATION` = whole word `united states`, `us`, `usa` or `global`; `UNKNOWN_LOCATIONS` = `"", no data found, unknown, n/a, na, none, tbd, tbc` | A14 |
| `P1_ALWAYS_REPORTABLE` | `True`; `P1` = `\s*(p\|priority\s*)?1(?!\d)`, case-insensitive, matched from the start | A15 |
| `DRAFT_EVERY_INCIDENT` | `True` | A16 |
| `reportable(met)` | `met` maps the four criteria to booleans. Q1 and (Q2 or Q3 or Q4) | A17 |
| `missing(details)` | the must fields that are empty; when `incident_status` is "resolved" (any case), every field in `FIELDS` is a must | A18 |

Models:
- `Role = Literal[*policy.ROLES]`.
- `Details`: built with `create_model`, `extra="forbid"`, one `str | None = None` per name in `FIELDS` and `EXTRA_FIELDS`, plus `app_codes: list[str] = []`.
- `NewIncident`: `number` matching `^INC\d{1,47}$`, `details: Details`.
- `Criterion`: `explanation: str`, `met: bool`, `confidence: High | Medium | Low`, in that order.
- `Assessment`: `data_system_impact` (Q1), `operational_impact` (Q2), `financial_reputational_impact` (Q3), `systemic_risk` (Q4), each a `Criterion`.
- `Prose`: `title, current_status, description, impact, management_actions, root_cause`, each a `str` whose `Field(description=...)` is the drafting instruction for that field, taken from the old `template_schema.json`.

## 5. `db.change` and `db.create`

- `change`: in one transaction, `SELECT ... FOR UPDATE` the incident, call `decide(row)`. If the incident is missing return `None`. If `decide` returns `{}`, write nothing and return the row. Otherwise merge the result into the row, `UPDATE` the columns `status, reportable, details, servicenow, pending, assessment, draft, comments, error` and set `claimed_at = NULL`, then insert one event whose `data` is the returned changes plus `note` if given. Return the row.
- `create`: one statement that inserts the incident (`ON CONFLICT DO NOTHING`) and its `create` event together. Returns the row, or `None` if the number exists.
- These two and the worker's claim are the only writes to `incidents`. `events` is never updated or deleted.
- The pool keeps its default size. Rows are dicts.

## 6. `workflow.decide`

Returns the columns to set, or raises `PermissionError`. `NEXT` maps each reviewer to the next one and the last to `closed`; `FIRST` is the first reviewer. Both come from `policy.REVIEW_CHAIN`.

First, for every action: the role must be in `policy.WHO[action]`, and if the action is in `MUST_HOLD` the role must equal `status`. `text` and `note` are stripped and at most 5,000 characters. `decide` never names a role. Then:

| Action | Condition | Sets |
|---|---|---|
| `edit` | not closed | `details` = old merged with body, validated by `Details` |
| `edit_draft` | draft exists; body keys are draft keys; values are strings | `draft` merged with body |
| `accept` | `pending` not empty, not closed | `details` merged with `pending` (validated); `pending = {}` |
| `dismiss` | `pending` not empty | `pending = {}` |
| `reassess` | status is a reviewer's | `status = assessing` |
| `approve` | not (`PENDING_BLOCKS_APPROVAL` and `pending` not empty) | `status = NEXT[status]` |
| `reject` | role is in `NEXT`; not closed; note; not a no-op (already not reportable and already at `NEXT[role]`) | `reportable = false`, `status = NEXT[role]`, `error = null` |
| `override` | `reportable` is false; note | `reportable = true`; `status = FIRST` if a draft exists, else `drafting` |
| `redraft` | reportable; at least one unresolved comment | `status = drafting` |
| `return` | reportable | `status = FIRST` |
| `retry` | `error` is set | `error = null` |
| `comment` | text not empty | append `{id: uuid hex, role, text, anchor: body.anchor, resolved: false, at: UTC ISO time}` |
| `edit_comment` | comment `body.id` has the same role and is unresolved; text not empty | that comment's `text` |
| `delete_comment` | same role, unresolved | comment removed |
| `resolve` / `reopen` | comment is unresolved / resolved | `resolved` flipped |

An unknown action raises `PermissionError`. Comments work in every status, including closed. Approval does not require resolved comments.

**`emailed(inc, fields)`** for a later email: `changed` = fields whose value differs from `inc.servicenow`. If none, return `{}`. Otherwise return `servicenow` merged with `changed`, and `pending` = (old `pending` merged with `changed`) minus any field that already equals `details`. On a closed incident `pending` is `{}`.

## 7. Agents (`agents.py`)

A step takes the incident row and returns the columns to set. `STEPS = {"assessing": assess, "drafting": draft}`.

**`assess`**
1. Lower-case the location and strip dots. If `LOCATION_RULE` is on, the location is not in `UNKNOWN_LOCATIONS` and `REPORTABLE_LOCATION` does not match: not reportable, `assessment = {"rule": "Incident location is not United States or Global"}`, no model call.
2. Otherwise load `apps.data` for `details.app_codes` and call `llm.ask("assessment", {"incident": details, "applications": apps}, Assessment)`.
3. `found = policy.reportable(...)` over the four `met` values. `p1 = P1_ALWAYS_REPORTABLE and P1 matches priority`.
4. If `p1` and not `found`, add `"rule": "P1 incidents are always reportable, but the AI found no reportable impact"` beside the four answers. This is the red flag the UI shows 1LOD.
5. Set `assessment`, `reportable = found or p1`, `note` = the `by` string from `ask`, and `status = drafting` if reportable or `DRAFT_EVERY_INCIDENT`, else `FIRST`. The rule result of step 1 sets status the same way.

**`draft`**
- Call `llm.ask("drafting", {"incident": details, "assessment": assessment, "current_draft": draft, "comments_to_address": unresolved comments}, Prose)`. First draft, redraft and the draft after a reassessment are this same call.
- Build 7 facts from `details` on every draft, each `"TBC"` when missing: `date_of_occurrence` (first `YYYY-MM-DD` in `incident_impact_start_time`), `type` (`incident_type`), `legal_entity`, `priority_rating` (priority with a leading `1 - ` or `P1 - ` rewritten as `P1 – `), `pir`, `incident_executive_lead_name`, `incident_executive_lead_contact`.
- Set `draft` = facts merged with the 6 prose fields, `status = FIRST`, `note = by`.

**`work()`**, one worker loop:
- Claim with one statement: set `claimed_at = now()` on the oldest incident whose status is in `STEPS`, `error IS NULL`, and `claimed_at` is null or older than 10 minutes, using `FOR UPDATE SKIP LOCKED`. Nothing claimed: sleep 2 seconds.
- Run the step with no lock or connection held. On an exception, log it and use `{"error": str(e)}` as the result.
- Apply through `db.change(number, "agent", step, ...)` only if the row's `claimed_at` still equals the claimed value; otherwise return `{}`. So any change during the model call drops the result, and the step runs again on the new row.
- A failing database must not kill the loop: log, sleep 2 seconds, continue.

**`llm.ask(prompt, inputs, schema)`**: system message is `prompts/<prompt>.md`, user message is `json.dumps(inputs)`. Use `client.beta.chat.completions.parse` with `response_format=schema`, timeout 120 seconds. Raise `ValueError` if nothing parsed. Return the parsed object and `"<model>, prompt <first 12 hex of the prompt file's git blob sha1>"`.

## 8. Intake and API

**`intake.parse(subject, body)`**: the number is the first `\bINC\d{1,47}\b` in subject then body; none raises `ValueError`. A line shaped `Label: value` (label is letters, spaces, `/`, `_`, `-`, up to 40 characters) starts a field if the lower-cased label is in `policy.LABELS`, or ends the current field if it is not. Other non-blank lines continue the current field; a blank line ends it. Return the number and the non-empty fields, stripped.

**`ingest`**: `db.create(number, "servicenow", Details(**fields).model_dump(), fields)`; if the number already exists, `db.change(number, "servicenow", "email", lambda inc: emailed(inc, fields))`.

**`collect`**: inside one connection, take `pg_try_advisory_xact_lock(2027)` and return if not granted. For each unread email in order: `ingest`, log and skip a `ValueError`, then `mark_read`. Any other error leaves the email unread. **`poll`**: `collect` every 30 seconds, surviving exceptions.

| Route | Does |
|---|---|
| `POST /api/incidents` | `X-Role` must be in `WHO["create"]`, else 403. Body `NewIncident`. `db.create(number, role, details, {})`. 201, or 409 if it exists |
| `GET /api/incidents` | all incidents not closed, newest first |
| `GET /api/incidents?closed=YYYY-MM` | incidents whose closing event falls in that month, with `closed_at`, by closing time |
| `GET /api/incidents/{number}` | the row, plus `events` as `[{at, role, action, note, status}]` in order, plus `previous_draft` (the draft in the second-latest event that set a draft). 404 if missing |
| `POST /api/incidents/{number}/{action}` | `X-Role: Role`, body `dict = {}`. `db.change(number, role, action, decide, body.get("note"))`. 404 if missing |
| `GET /api/apps/{code}` | `leanix.lookup`, 404 if none |

Every incident returned also carries `missing = policy.missing(details)`. `PermissionError` returns 403 and Pydantic `ValidationError` returns 422, both as `{"detail": ...}`. Startup: `db.init()`, then `WORKERS` daemon threads running `agents.work` and, if `INTAKE` is 1, one running `intake.poll`. Shutdown: close the pool. The same image can so run as API only, workers only or mailbox reader only.

## 9. Prompts

Copy assessment v11 and drafting v4 from the old repo, then:

- `assessment.md`: keep role, Q1 to Q4 with thresholds, the containment check, the deadline/channel override, confidence calibration and the four examples. Drop the "begin with Yes or No" format and the MIMT-draft, reviewer-feedback and similar-incident notes. Paste in the 15 regulatory requirement rows. Say `applications` is catalogue context and a criticality label alone is never evidence.
- `drafting.md`: keep the style guide, field rules, early-stage sentences and self-check. Drop the workflow narrative. Add: when `comments_to_address` is not empty, change only what the comments ask and return everything else verbatim; when `current_draft` exists with no comments, bring it in line with the incident and keep human wording that is still true; a missing fact is written "TBC", never invented; the incident may have been assessed as not reportable and is drafted all the same.

**`evaluate.run(cases)`**, for a model or prompt change. `cases` is a JSON-lines file of `{"number", "details", "reportable"}`. For each case, build an incident row in memory from `Details(**details)`, run `agents.assess`, then `agents.draft`. Print each case assessed wrong and the count right with the model's name. Write every row `{number, expected, got, by, assessment, draft}` to `<cases stem>.<LLM_MODEL>.jsonl` beside the cases file. Return the share right. It never writes to `incidents`. Run as `LLM_MODEL=<model> python -m backend.evaluate evaluation/cases.jsonl`; the entry point calls `db.init()` first. Prompts are read from file at every call, and their versions are git history: no prompt-version folder or switch.

## 10. Tests that must pass

`test_workflow.py` (no database): every row of the section 6 table with the default policy, each refusal condition, `policy.missing`, and `emailed`: a repeated email returns `{}`; changes accumulate; a field that returns to the `details` value leaves `pending`; a dismissed change is not offered again; a closed incident gets `pending = {}`. One test changes policy and checks the behaviour follows: `accept` given to the reviewer holding the incident, `PENDING_BLOCKS_APPROVAL` off, `edit` given to lod1 as well.

`test_end_to_end.py` (real Postgres, only the model, mailbox and LeanIX faked; it must refuse a database without "test" in its name):
1. Reportable path from create to closed, with `missing`, comment, draft edit, redraft, `previous_draft`, the event order, and the closed-month list.
2. The location rule makes no assessment call and the incident is still drafted. A P1 the model agrees with has no `rule`. A P1 the model rejects is reportable with `rule`. Q2 alone is not reportable, is drafted, and an override returns it to 1LOD with that draft.
3. With `DRAFT_EVERY_INCIDENT`, `P1_ALWAYS_REPORTABLE` and `LOCATION_RULE` all off: a non-US P1 the model rejects is not reportable, has no draft, and an override sends it to drafting.
4. A failed step sets `error` and keeps the status; `retry` runs it again. A rejection during a step wins and the late result changes nothing.
5. Emails: parse, create, a stray email is marked read, a change fills `pending` and blocks approval, a repeat is a no-op, `accept` re-assesses nothing, `reassess` runs both agents again.
6. A comment added while a draft is being written restarts the draft, and the winning draft saw it.
7. Eight workers on twelve incidents run each step exactly once.
8. `evaluate.run` on three cases with one wrong returns 2/3, writes the answers file with drafts, and leaves the database incident of the same number untouched.

## 11. Rules for the coding agent

1. A business assumption is a line in `policy.py` with its id, never a literal elsewhere. `decide` never names a role. Conditions and effects live only in `workflow.decide`, `workflow.emailed`, `agents.assess`, `agents.draft` and `intake.parse`.
2. No new file, table, column, route, dependency, parameter or config value unless a requirement needs it.
3. No wrappers, base classes, service layers, util modules or re-exports. No function called from one place that is shorter than its call. No optional parameter no caller passes.
4. Comments say why, in one line. A known limit is marked `# shortcut: <limit>, <when to upgrade>`.
5. Nothing is kept in process memory that a second replica would need.
6. No model call ever reads an email. After creation an email never writes `details`.
7. Prompts and model answers are not logged.

## 12. Build order

0. From an OCP pod, make one structured-output call to the gateway. If it rejects a JSON schema, `ask` requests a JSON object and validates it with `schema.model_validate_json`. Read `ocp/` for the start command, port, variable names and probes. Get three real ServiceNow emails and the mailbox access method.
1. `schema.sql`, `db.py`, a scratch database `anchor_test`. Load `apps` from `anchor_ai_dev.cuso_applications` (`code, name, data || {description}`).
2. `policy.py`, `models.py`, `workflow.py`, `test_workflow.py`.
3. `llm.py`, prompts.
4. `agents.py`, `intake.py`, `api.py`, `evaluate.py`, stubs for `mailbox.py` and `leanix.py`, `main.py`, `test_end_to_end.py`.
5. `mailbox.py`, `leanix.py`, one real email end to end. Fill `evaluation/cases.jsonl` from the old evaluation data.

## 13. Not built, by assumption

No auth. No sending to regulators and no record that a notification was sent. No update notification after closing. A later email is held, not applied. No migration of old data. No automatic score for drafts. Each is a row or an open question in the full plan's section 1, with the cost of changing it.
