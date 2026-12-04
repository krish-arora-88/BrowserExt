# Anchor AI backend v2: build spec

The compact version of `anchor-ai-backend-v2-architecture.md`. Same backend, same database. Build from this file. The full plan holds the reasoning, the "why not X" answers and a tested reference implementation; open it only if something here is unclear.

Stack: Python 3.13, FastAPI, uvicorn, psycopg 3 with `psycopg_pool`, the `openai` SDK, Pydantic v2, Postgres. Dev: pytest. No other dependency. Target size: about 450 lines of Python in 9 files.

## 1. What it does

1. ServiceNow emails a mailbox. The first email for an incident number creates the incident by fixed rules (no model). It starts in `assessing`.
2. The assessment agent decides reportable or not. Reportable goes to the drafting agent, then 1LOD, then 2LOD, then closed (handed to Reg Relations). Not reportable goes to 1LOD, then 2LOD, to confirm.
3. A later email never changes the incident. Its changes wait in `pending` until MIMT accepts or dismisses them. Everyone can see them.
4. MIMT can edit details any time before closing. Nothing is re-assessed unless MIMT asks.

## 2. Database (`backend/schema.sql`, applied at startup)

```sql
SELECT pg_advisory_xact_lock(2026);  -- replicas apply the schema one at a time

CREATE TABLE IF NOT EXISTS incidents (
  number     text PRIMARY KEY,
  status     text NOT NULL DEFAULT 'assessing' CHECK (status IN ('assessing', 'drafting', 'lod1', 'lod2', 'closed')),
  reportable boolean,                      -- NULL until assessed
  details    jsonb NOT NULL,               -- models.Details; after creation only MIMT changes it
  servicenow jsonb NOT NULL DEFAULT '{}',  -- the fields as ServiceNow last emailed them
  pending    jsonb NOT NULL DEFAULT '{}',  -- emailed changes waiting for MIMT
  assessment jsonb,                        -- models.Assessment, optionally plus "rule"; or only {"rule": ...}
  draft      jsonb,                        -- 13 template fields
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
| `backend/models.py` | `Role`, `Details`, `NewIncident`, `Criterion`, `Assessment`, `Prose` |
| `backend/workflow.py` | `NEXT`, `decide(inc, role, action, body) -> dict`, `emailed(inc, fields) -> dict`. Pure: no DB, no model |
| `backend/db.py` | `pool`, `init()`, `query(sql, *args) -> list[dict]`, `create(number, role, details, servicenow) -> dict \| None`, `change(number, role, action, decide, note=None) -> dict \| None` |
| `backend/llm.py` | `ask(prompt, inputs, schema) -> (parsed, by)` |
| `backend/agents.py` | `assess(inc)`, `draft(inc)`, `STEPS`, `work()` |
| `backend/intake.py` | `LABELS`, `parse(subject, body)`, `ingest(subject, body)`, `collect()`, `poll()` |
| `backend/mailbox.py` | `unread() -> [(id, subject, body)]` oldest first, plain-text body; `mark_read(id)`. Written once RBC says how the mailbox is read (Graph or IMAP) |
| `backend/leanix.py` | `lookup(code) -> dict \| None`. Port from the old LeanIX service: PingFederate token, then LeanIX token, then one GraphQL query by upper-cased external id. No token cache |
| `backend/api.py` | 5 routes, no business rules |
| `backend/prompts/assessment.md`, `drafting.md` | system prompts, carried over from the old repo (section 9) |
| `tests/test_workflow.py`, `tests/test_end_to_end.py` | section 10 |

Environment, each read in the module that uses it: `DATABASE_URL`, `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL`, plus mailbox and LeanIX variables. No `.env` loader.

## 4. Models

- `Role = Literal["mimt", "lod1", "lod2"]`. No auth yet: the role comes from the `X-Role` header. Mark it `# shortcut`.
- `Details`: `extra="forbid"`. Every field is `str | None = None`: `incident_title, incident_type, incident_status, priority, legal_entity, location, impacted_applications, incident_description, business_impact, incident_manager, incident_impact_start_time, change_in_priority_and_details, incident_created_time, impact_duration, incident_closed_time, change_related, resolving_group, root_cause, management_actions, pir, incident_executive_lead_name, incident_executive_lead_contact`. Plus `app_codes: list[str] = []`.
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

Returns the columns to set, or raises `PermissionError`. `NEXT = {"lod1": "lod2", "lod2": "closed"}`. A reviewer is lod1 or lod2. The holder is the reviewer whose role equals `status`. `text` and `note` are stripped and at most 5,000 characters.

| Action | Who | Condition | Sets |
|---|---|---|---|
| `edit` | mimt | not closed | `details` = old merged with body, validated by `Details` |
| `edit` | holder | draft exists; body keys are draft keys; values are strings | `draft` merged with body |
| `accept` | mimt | `pending` not empty, not closed | `details` merged with `pending` (validated); `pending = {}` |
| `dismiss` | mimt | `pending` not empty | `pending = {}` |
| `reassess` | mimt | status is lod1 or lod2 | `status = assessing` |
| `approve` | holder | `pending` empty | `status = NEXT[status]` |
| `reject` | reviewer, holding or not | not closed; note; not a no-op (already not reportable and already at `NEXT[role]`) | `reportable = false`, `status = NEXT[role]`, `error = null` |
| `override` | holder | `reportable` is false; note | `reportable = true`; `status = lod1` if a draft exists, else `drafting` |
| `redraft` | holder, lod1 only | reportable; at least one unresolved comment | `status = drafting` |
| `return` | holder, lod2 only | reportable | `status = lod1` |
| `retry` | anyone | `error` is set | `error = null` |
| `comment` | reviewer | text not empty | append `{id: uuid hex, role, text, anchor: body.anchor, resolved: false, at: UTC ISO time}` |
| `edit_comment` | reviewer | comment `body.id` has the same role and is unresolved; text not empty | that comment's `text` |
| `delete_comment` | reviewer | same role, unresolved | comment removed |
| `resolve` / `reopen` | reviewer | comment is unresolved / resolved | `resolved` flipped |

Anything else raises `PermissionError`. Comments work in every status, including closed. Approval does not require resolved comments.

**`emailed(inc, fields)`** for a later email: `changed` = fields whose value differs from `inc.servicenow`. If none, return `{}`. Otherwise return `servicenow` merged with `changed`, and `pending` = (old `pending` merged with `changed`) minus any field that already equals `details`. On a closed incident `pending` is `{}`.

## 7. Agents (`agents.py`)

A step takes the incident row and returns the columns to set. `STEPS = {"assessing": assess, "drafting": draft}`.

**`assess`**
1. Lower-case the location and strip dots. If it is not one of `"", no data found, unknown, n/a, na, none, tbd, tbc` and does not contain the whole word `united states`, `us`, `usa` or `global`: not reportable, `assessment = {"rule": "Incident location is not United States or Global"}`, no model call.
2. Otherwise load `apps.data` for `details.app_codes` and call `llm.ask("assessment", {"incident": details, "applications": apps}, Assessment)`.
3. `found = Q1.met and (Q2.met or Q3.met or Q4.met)`.
4. P1 means priority matches `\s*(p|priority\s*)?1(?!\d)` case-insensitively from the start. A P1 is reportable whatever the model found. If it is P1 and `found` is false, add `"rule": "P1 incidents are always reportable, but the AI found no reportable impact"` beside the four answers. This is the red flag the UI shows 1LOD.
5. Set `assessment`, `reportable = found or p1`, `status = drafting` if reportable else `lod1`, and `note` = the `by` string from `ask`.

**`draft`**
- Call `llm.ask("drafting", {"incident": details, "assessment": assessment, "current_draft": draft, "comments_to_address": unresolved comments}, Prose)`. First draft, redraft and the draft after a reassessment are this same call.
- Build 7 facts from `details` on every draft, each `"TBC"` when missing: `date_of_occurrence` (first `YYYY-MM-DD` in `incident_impact_start_time`), `type` (`incident_type`), `legal_entity`, `priority_rating` (priority with a leading `1 - ` or `P1 - ` rewritten as `P1 – `), `pir`, `incident_executive_lead_name`, `incident_executive_lead_contact`.
- Set `draft` = facts merged with the 6 prose fields, `status = lod1`, `note = by`.

**`work()`**, one worker loop; `api.py` starts 2 as daemon threads:
- Claim with one statement: set `claimed_at = now()` on the oldest incident whose status is in `STEPS`, `error IS NULL`, and `claimed_at` is null or older than 10 minutes, using `FOR UPDATE SKIP LOCKED`. Nothing claimed: sleep 2 seconds.
- Run the step with no lock or connection held. On an exception, log it and use `{"error": str(e)}` as the result.
- Apply through `db.change(number, "agent", step, ...)` only if the row's `claimed_at` still equals the claimed value; otherwise return `{}`. So any change during the model call drops the result, and the step runs again on the new row.
- A failing database must not kill the loop: log, sleep 2 seconds, continue.

**`llm.ask(prompt, inputs, schema)`**: system message is `prompts/<prompt>.md`, user message is `json.dumps(inputs)`. Use `client.beta.chat.completions.parse` with `response_format=schema`, timeout 120 seconds. Raise `ValueError` if nothing parsed. Return the parsed object and `"<model>, prompt <first 12 hex of the prompt file's git blob sha1>"`.

## 8. Intake and API

**`intake.parse(subject, body)`**: the number is the first `\bINC\d{1,47}\b` in subject then body; none raises `ValueError`. A line shaped `Label: value` (label is letters, spaces, `/`, `_`, `-`, up to 40 characters) starts a field if the lower-cased label is in `LABELS`, or ends the current field if it is not. Other non-blank lines continue the current field; a blank line ends it. Return the number and the non-empty fields, stripped. `LABELS` maps email labels to `Details` fields and is a guess until real emails arrive; mark it `# shortcut`. Start with: short description → `incident_title`, type → `incident_type`, state → `incident_status`, impact start → `incident_impact_start_time`, priority change → `change_in_priority_and_details`, created → `incident_created_time`, closed → `incident_closed_time`, executive lead → `incident_executive_lead_name`, executive lead contact → `incident_executive_lead_contact`, description → `incident_description`, and each other field under its own name with spaces for underscores.

**`ingest`**: `db.create(number, "servicenow", Details(**fields).model_dump(), fields)`; if the number already exists, `db.change(number, "servicenow", "email", lambda inc: emailed(inc, fields))`.

**`collect`**: inside one connection, take `pg_try_advisory_xact_lock(2027)` and return if not granted. For each unread email in order: `ingest`, log and skip a `ValueError`, then `mark_read`. Any other error leaves the email unread. **`poll`**: `collect` every 30 seconds, surviving exceptions; one daemon thread.

| Route | Does |
|---|---|
| `POST /api/incidents` | `X-Role` must be mimt. Body `NewIncident`. `db.create(number, "mimt", details, {})`. 201, or 409 if it exists |
| `GET /api/incidents` | all incidents not closed, newest first |
| `GET /api/incidents?closed=YYYY-MM` | incidents whose closing event falls in that month, with `closed_at`, by closing time |
| `GET /api/incidents/{number}` | the row, plus `events` as `[{at, role, action, note, status}]` in order, plus `previous_draft` (the draft in the second-latest event that set a draft). 404 if missing |
| `POST /api/incidents/{number}/{action}` | `X-Role: Role`, body `dict = {}`. `db.change(number, role, action, decide, body.get("note"))`. 404 if missing |
| `GET /api/apps/{code}` | `leanix.lookup`, 404 if none |

`PermissionError` returns 403 and Pydantic `ValidationError` returns 422, both as `{"detail": ...}`. Startup: `db.init()`, 2 worker threads, 1 poll thread. Shutdown: close the pool.

## 9. Prompts

Copy assessment v11 and drafting v4 from the old repo, then:

- `assessment.md`: keep role, Q1 to Q4 with thresholds, the containment check, the deadline/channel override, confidence calibration and the four examples. Drop the "begin with Yes or No" format and the MIMT-draft, reviewer-feedback and similar-incident notes. Paste in the 15 regulatory requirement rows. Say `applications` is catalogue context and a criticality label alone is never evidence.
- `drafting.md`: keep the style guide, field rules, early-stage sentences and self-check. Drop the workflow narrative. Add: when `comments_to_address` is not empty, change only what the comments ask and return everything else verbatim; when `current_draft` exists with no comments, bring it in line with the incident and keep human wording that is still true; a missing fact is written "TBC", never invented.

## 10. Tests that must pass

`test_workflow.py` (no database): every row of the section 6 table, each refusal condition, and `emailed`: a repeated email returns `{}`; updates accumulate; a field that returns to the `details` value leaves `pending`; a dismissed change is not offered again; a closed incident gets `pending = {}`.

`test_end_to_end.py` (real Postgres, only the model, mailbox and LeanIX faked; it must refuse a database without "test" in its name):
1. Reportable path from create to closed, with comment, draft edit, redraft, `previous_draft`, the event order, and the closed-month list.
2. Location rule makes no model call. A P1 the model agrees with has no `rule`. A P1 the model rejects is reportable with `rule` and a draft. Q2 alone is not reportable.
3. A failed step sets `error` and keeps the status; `retry` runs it again. A rejection during a step wins and the late result changes nothing.
4. Emails: parse, create, a stray email is marked read, an update fills `pending` and blocks approval, a repeat is a no-op, `accept` re-assesses nothing, `reassess` runs both agents again.
5. A comment added while a draft is being written restarts the draft, and the winning draft saw it.
6. Eight workers on twelve incidents run each step exactly once.

## 11. Rules for the coding agent

1. Business rules live only in `workflow.decide`, `workflow.emailed`, `agents.assess`, `agents.draft` and `intake.parse`.
2. No new file, table, column, route, dependency, parameter or config value unless a requirement needs it.
3. No wrappers, base classes, service layers, util modules or re-exports. No function called from one place that is shorter than its call. No optional parameter no caller passes.
4. Comments say why, in one line. A known limit is marked `# shortcut: <limit>, <when to upgrade>`.
5. Nothing is kept in process memory that a second replica would need.
6. No model call ever reads an email. After creation an email never writes `details`.
7. Prompts and model answers are not logged.

## 12. Build order

0. From an OCP pod, make one structured-output call to the gateway. If it rejects a JSON schema, `ask` requests a JSON object and validates it with `schema.model_validate_json`. Read `ocp/` for the start command, port, variable names and probes. Get three real ServiceNow emails and the mailbox access method.
1. `schema.sql`, `db.py`, a scratch database `anchor_test`. Load `apps` from `anchor_ai_dev.cuso_applications` (`code, name, data || {description}`).
2. `models.py`, `workflow.py`, `test_workflow.py`.
3. `llm.py`, prompts.
4. `agents.py`, `intake.py`, `api.py`, stubs for `mailbox.py` and `leanix.py`, `main.py`, `test_end_to_end.py`.
5. `mailbox.py`, `leanix.py`, one real email end to end.

## 13. Not built, by decision

No auth. No sending to regulators and no record that a notification was sent. No update notification after closing. No draft for a not-reportable incident. No migration of old data. No evaluation suite. Each is an open question in the full plan, section 1.
