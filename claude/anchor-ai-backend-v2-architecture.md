# Anchor AI backend v2: architecture plan

Revision 3. Built from scratch, UI kept. Sections 1 to 13 are for people. The coding agent needs section 2, section 10 and the appendix.

**The whole backend:** 3 tables, 7 Python files, 5 routes, 2 LLM calls, 4 dependencies. Six of the files are written and total 362 lines; the seventh, `leanix.py`, is a port of about 35 lines (section 8). `schema.sql` is 32 lines. The old backend was 47 files and about 8,000 lines.

**What has been run:** the appendix code passes 37 tests against a real Postgres 16 with only the model and LeanIX faked. That covers every path in section 2, both rules, the decision tree, failure and retry, a rejection and a comment that each land while an agent is working, and 8 workers competing for 12 incidents with each step running exactly once. It has not been run against the RBC LLM gateway, LeanIX or OCP.

---

## 1. Decisions

**Confirmed**

| Decision | What follows from it |
|---|---|
| A MIMT edit never re-runs the assessment. | The P1 rule and the location rule judge the details as they were when the assessment ran. If MIMT later raises the priority to P1 or changes the location, the catch is a LOD override or rejection. An edit that lands while a step is still running is different: that step restarts on the new details, because it had not produced a result yet. |
| A redraft copies the seven factual fields from the incident again. | MIMT's edits reach the notification at the next redraft. A LOD's edit to one of those seven fields lasts only until the next redraft; the lasting fix is a MIMT edit. |

**To confirm.** Each one is a small change, so none blocks the build.

| # | Decision taken in this plan | Why it needs a yes |
|---|---|---|
| 1 | Comments live in **one** `comments` JSON column. | The old code kept two comment tables and mirrored them into `lod1_comments` and `lod2_comments`. Each comment already carries its role, so one column holds everything. |
| 2 | A P1 skips the model, as the current code does. | On Nov 9 Sparsha asked for a red flag when the model finds no impact on a P1. That needs the model to run on P1s. To switch: delete the P1 line in `assess` and OR the P1 test into the result. |
| 3 | The UI sends the codes of the impacted applications as `app_codes`. | It already looks applications up by code through LeanIX. An exact catalogue lookup then replaces the fuzzy matcher. With no codes, the assessment runs without catalogue context. |
| 4 | Exports are built in the UI from `GET /api/incidents?closed=YYYY-MM`. | The old backend produced the Excel workbook and the zip of Word documents. If server downloads are preferred, that is one more file of about 35 lines using only the standard library (CSV, not xlsx). |
| 5 | No Reg Relations step, no evaluation suite, no batch CLI. | The old Reg Relations endpoint changed no status. The evaluation gap is in section 12. |
| 6 | Location is free text, matched on the words "United States", "US", "USA" (with or without dots) and "Global". | A city alone, such as "New York", reads as not US, so the incident is marked not reportable by rule and shown to both LODs. If the form's location is a fixed list, make the field a `Literal` and delete the pattern. |
| 7 | An approval does not require every comment to be resolved, and comments stay open for writing after an incident closes. | The old workflow document says comments ignore the workflow stage. This plan keeps that. |
| 8 | Nothing is migrated. Incidents open in the old system are finished there, and its history stays there, read-only. | The alternative is a one-off script per old table. |

---

## 2. Workflow

`status` names who holds the ticket: an agent (`assessing`, `drafting`) or a person (`lod1`, `lod2`). Everyone can read everything.

```
create ─▶ assessing ──reportable──▶ drafting ─▶ lod1 ──approve──▶ lod2 ──approve──▶ closed
              │                                  ▲ │                │
              └────────not reportable────────────┘ └◀────return─────┘
```

| Action | Who | Condition | Effect |
|---|---|---|---|
| create | mimt | intake form valid | incident starts in `assessing` |
| `edit` | mimt | not closed | merges fields into `details`, re-validated; nothing is re-assessed |
| `edit` | lod1 or lod2, holding the ticket | a draft exists; values are text | merges fields into `draft`; no agent run |
| `approve` | lod1, holding | | → `lod2` (reportable or not) |
| `approve` | lod2, holding | | → `closed` |
| `return` | lod2, holding | reportable | → `lod1`; 2LOD explains with comments |
| `redraft` | lod1, holding | reportable, at least one open comment | → `drafting` → back to `lod1` |
| `override` | lod1 or lod2, holding | not reportable, note required | `reportable = true` → `drafting`, or `lod1` if a draft exists |
| `reject` | lod1 or lod2, **holding or not** | not closed, note required | `reportable = false`. By 1LOD it waits for 2LOD. By 2LOD it closes. |
| `retry` | anyone | an agent step failed | clears `error`; a worker runs the step again |
| `comment` | lod1 or lod2 | 1 to 5,000 characters | appends a comment, optionally anchored to highlighted text |
| `edit_comment`, `delete_comment` | the comment's author role | comment is open | |
| `resolve`, `reopen` | lod1 or lod2 | comment is open, or resolved | comments never auto-resolve |

A note is at most 5,000 characters.

Agent steps (role `agent`):

- **assessing**
  1. Location known and not United States or Global → not reportable. No model call.
  2. P1 → reportable. No model call.
  3. Otherwise one model call answers the four FRB questions. `reportable = Q1 and (Q2 or Q3 or Q4)`.
  4. Reportable goes to `drafting`. Not reportable goes to `lod1`.
- **drafting**: one model call writes the 6 prose fields. It receives the incident, the assessment, the current draft with human edits, and every open comment from both LODs. First draft and redraft are the same call. The 7 factual fields are copied from the incident on every draft. Always lands on `lod1`.

The order of rules 1 and 2 and the decision tree come from the old end-to-end workflow document.

**An agent result is applied only if nothing has changed the incident since the worker claimed it.** A comment, an edit or a rejection during the model call releases the worker's lease. Its result is then dropped, and if the step is still due, a worker runs it again on the current row. So a draft never ignores a comment that arrived while it was being written, and a result from an earlier run can never overwrite later work.

All of this is one pure function, `workflow.decide`, plus `agents.assess` and `agents.draft`. Those are the only places a business rule may live.

---

## 3. Data model

Three tables. The DDL in the appendix documents each column.

- **`incidents`**: one row per incident, the current state. `details`, `assessment`, `draft` and `comments` are JSON because they are always read and written whole, never queried by field, and the form's field list changes more often than the workflow does.
- **`events`**: only ever inserted into. Every change writes one row holding the columns it set, plus the note. This one table is the audit trail, the UI activity log, the draft history behind Diff, and the source of the closing time. An agent's event also names the model and the prompt version that produced it.
- **`apps`**: the CUSO application catalogue (about 2,600 rows), read-only. It holds what the assessment reads about an application: criticality, data classification, SOX and payment flags. Load once:

```sql
INSERT INTO apps SELECT app_code, app_name, data || jsonb_build_object('description', app_description)
FROM anchor_ai_dev.cuso_applications;
```

`apps` and LeanIX are two sources with two jobs. LeanIX is called live by the intake form to turn a typed code into a name and description. `apps` gives the assessment the CUSO attributes. Likewise `impacted_applications` is MIMT's wording for the notification, and `app_codes` are the keys into `apps`.

Regulatory Requirements (15 static rows, always sent in full) move into `prompts/assessment.md`. They are prompt text, not data.

---

## 4. Files

```
main.py                         replaced: two lines that start uvicorn on backend.api:app
ocp/                            exists; check it first (section 13, step 0)
backend/
  schema.sql            32      3 tables and 3 indexes, applied at startup
  models.py             73      every shape that enters the system: the form, the request, the model's answers
  workflow.py           73      decide(): every human action, pure
  db.py                 37      pool, query(), change()
  llm.py                24      ask(prompt, inputs, schema)
  agents.py             78      assess(), draft(), and the worker loop that claims and runs them
  api.py                77      5 routes, no logic
  leanix.py            ~35      application lookup, ported from the old service (section 8)
  prompts/assessment.md         system prompt: FRB criteria + regulatory requirements
  prompts/drafting.md           system prompt: style guide
tests/
  test_workflow.py              31 cases for decide(); needs nothing
  test_end_to_end.py            6 tests through the API and workers; needs a scratch Postgres
```

Dependencies: `fastapi`, `uvicorn`, `psycopg[binary,pool]`, `openai` (which brings `httpx` and `pydantic`). Dev: `pytest`. Pin the versions in the requirements file at the first build, because `llm.py` uses a `beta` endpoint of the SDK.

Environment: `DATABASE_URL`, `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL`, plus the LeanIX variables. Each is read in the one module that uses it. Put the schema in the DSN (`?options=-csearch_path%3Danchor`). Nothing loads a `.env` file: OCP injects the variables, and locally they are exported in the shell.

Three ideas carry the design:

1. **One way to change an incident's data.** `db.change()` locks the row, asks a function what to set, updates, and logs the event, in one transaction. A change cannot skip the audit log, and two users cannot overwrite each other. Two statements sit outside it on purpose: `CREATE` in `api.py` inserts the row and its event together, and `CLAIM` in `agents.py` sets only the lease.
2. **One place for rules.** `workflow.decide()` is pure, so it is tested without a database or a model.
3. **Status is the queue.** An incident whose status is `assessing` or `drafting` is work. Workers claim it from Postgres with a lease. Retry, crash recovery, dropping a stale result and the normal path are the same code. There are no DB triggers, no LISTEN/NOTIFY, no job table.

Where each shape lives: the form, the create request and the model's answers are in `models.py`. A comment is built in one place, `decide`. A draft is the six `Prose` fields plus the seven facts built in `agents.draft`.

---

## 5. API

The role comes from an `X-Role` header (`mimt`, `lod1`, `lod2`). There is no auth yet; see section 12.

| Route | Does |
|---|---|
| `POST /api/incidents` | mimt creates `{number, details}`. Validated against `models.Details`. Returns the row in `assessing`. |
| `GET /api/incidents` | every open incident, full rows. Feeds the queues. |
| `GET /api/incidents?closed=YYYY-MM` | incidents closed in that month, with `closed_at`. Feeds the dashboard, the archive and the exports. |
| `GET /api/incidents/{number}` | the full row, a light activity log (`at`, `role`, `action`, `note`, `status`), and `previous_draft` |
| `POST /api/incidents/{number}/{action}` | every action in section 2. Body, when the action needs one: `{note}`, `{text, anchor}`, `{id}`, `{id, text}`, or the fields to edit. Returns the updated row. |
| `GET /api/apps/{code}` | LeanIX lookup for the intake form; 404 if no match |

Errors: 403 not allowed in this state, 404 unknown incident, 409 duplicate number, 422 invalid input. Anything else is a 500, which means a bug.

Only the create request is typed in OpenAPI. The action body is a plain object that `decide` validates, and responses are rows as stored.

**What the UI has to change.** This is the largest piece of work left, and this plan does not design it.

- Call one action route in place of the 16 review and comment routes, with the new status names.
- Send `app_codes` from its LeanIX lookup with the intake form.
- **Polling:** while status is `assessing` or `drafting`, re-fetch the incident every few seconds. If `error` is set, show it with a Retry button.
- **Diff:** `draft` against `previous_draft`, the version before the last change.
- **Dashboard and exports:** from `?closed=YYYY-MM`. Time taken is `closed_at - created_at`. The FRB sheet is the rows with `reportable = true`. Per-stage times come from an incident's activity log. The UI builds the Excel and Word files (decision 4).

---

## 6. Agents and prompts

- Code holds no prose and prompts hold no code. The user message is the inputs as JSON. The instructions are the `.md` system prompt plus the field descriptions on the Pydantic output model.
- `Assessment` returns `met: bool` per criterion. The old "does the text start with yes" check is gone. The decision tree is applied in code; the model never sets the flag. `confidence` is stored and shown to the reviewer; no code branches on it.
- `template_schema.json` is replaced by the `Prose` field descriptions.
- **Each agent event records the model name and the prompt's git blob id.** `git log --find-object=<id>` finds the commit that wrote that prompt, so a decision can be traced to the exact prompt text.

**Carry the tuned prompts over.** They are the one asset worth keeping, and they are not in this document. The live versions are assessment v11 and drafting v4. Copy the real text from the old repo's history, then:

- `assessment.md`: keep role and mindset, Q1 to Q4 with their thresholds, the containment check, the deadline/channel override, confidence calibration and the four reference examples. Drop the "begin with Yes or No" format, the MIMT-draft, reviewer-feedback and similar-incident context notes. Paste in the 15 regulatory requirement rows. Say that `applications` is catalogue context and that a criticality label alone is never evidence.
- `drafting.md`: keep the style guide, field rules, early-stage sentences and self-check. Drop the workflow narrative and the baseline and stage text. Add the redraft rule: when `comments_to_address` is not empty, change only what the comments ask for and return every other field and sentence verbatim.

Prompts and model answers are not written to the log. When a step fails, the error message is stored on the incident and shown; if the model refused, its refusal text is part of that message.

---

## 7. Scaling and operations

Volume is tens of incidents a month. The lease is there for correctness: crash recovery, retry and dropping stale results. Running any number of workers and replicas safely comes with it at no extra code.

| Concern | How it is handled |
|---|---|
| More API traffic | The API holds no state. Add replicas behind the OCP route. |
| More agent work | Each replica starts 2 worker threads. A worker claims one incident with `FOR UPDATE SKIP LOCKED` and a 10-minute lease, so no two workers take the same step. Add replicas or raise the thread count. |
| A worker or pod dies mid-step | The lease expires and another worker takes the incident. Nothing is lost and nothing needs a restart. A deploy during a model call therefore delays that incident by up to 10 minutes. |
| People acting while an agent works | The model call holds no lock or connection. The action goes through and releases the lease (section 2). |
| A step fails | The incident keeps its status with `error` set, and waits for someone to click Retry. Nothing alerts; see section 12. |
| Growing history | The open list reads a partial index over open incidents only. Closed incidents are read one month at a time through an index on the closing event. |
| Replicas starting together | `schema.sql` takes an advisory lock, so they apply it one at a time. |
| A new human action | one `case` in `decide` and one test line |
| A new review stage | an entry in `NEXT`, the role in `Role`, the status in the `CHECK` constraint, and its `redraft` or `return` rule |
| A new agent step | one function, one entry in `STEPS`, and the status in the `CHECK` constraint |

Measured on revision 2 with 200,000 closed incidents and 400,000 events: open list, work claim and incident detail each under 0.1 ms. The queries and indexes have not changed since.

---

## 8. Why not X

The questions a reviewer will ask, each with the reason for the choice made.

| Why not... | Because |
|---|---|
| a job-queue library (Procrastinate, PGQueuer, Celery) | A job table would repeat what `status` already says, and the two could disagree. The claim is five lines of SQL on the row that already exists. |
| LISTEN/NOTIFY in place of a 2-second poll | The old system had it. It needs a dedicated connection per worker and still needs a poll for notifications missed during a restart. Two seconds is invisible next to a model call. |
| a state-machine library | Every rule also depends on the role and on data (a note, an open comment, an existing draft). The library would hold the arrows and `decide` would still hold the rules. |
| an ORM | There are nine SQL statements. |
| a migration tool (Alembic) now | There is no production data to migrate. Section 12 says when to add it. |
| a `closed_at` column | The closing event already has the time and cannot drift from the audit trail. A column would be set in two rules and would put a clock into a pure function. |
| a `comments` table | No query ever asks for comments on their own. They load with the incident, and their history is in `events`. |
| a typed body per action | Twelve actions share one route. A union of body models would be more code than the checks in `decide`, which the unit tests cover. |
| a separate worker deployment | Two threads per API pod are enough for tens of incidents a month. `agents.work` is already a plain function, so moving it to its own deployment later is a start command, not a redesign. |
| websockets or server-sent events for the UI | Polling one incident every few seconds while an agent works is a few requests per incident. |
| LangChain or an agent framework | Each step is one structured call with fixed inputs. There is no tool use and no loop. |
| a database trigger or grant to make `events` append-only | A grant is the right tool and needs a second database role, which is an OCP setup decision. Until then no statement in the code updates or deletes an event. See section 12. |
| a larger connection pool | A connection is held for one short transaction, never during a model call. The default of 4 serves the two workers and the API. |

---

## 9. LeanIX lookup

`leanix.lookup(code) -> dict | None`, called by `GET /api/apps/{code}`. Returns the app code, name, display name and description, or `None` when there is no match.

Port it from the old LeanIX service rather than rewriting it, because the GraphQL query and the second token header must match what the gateway expects:

1. PingFederate token: client-credentials grant with the Apigee client id and secret.
2. LeanIX token: client-credentials grant against the LeanIX auth URL, client id `apitoken`, the LeanIX API token as the secret, sent with the PingFederate bearer token.
3. One GraphQL query for the Application fact sheet whose external id is the upper-cased app code. Both tokens go in the request headers.

Keep: the 10-second timeout, the CA bundle, and the 403 message that says the Apigee app must be subscribed to both LeanIX APIs. Drop: the token cache, its lock and the 401 refresh-and-retry. Fetch both tokens on each lookup and mark it `# shortcut: three HTTP calls per lookup; cache the tokens if lookups become frequent`. The form calls this once per application typed.

---

## 10. Rules for the coding agent

Save this section as `AGENTS.md` in the repo root.

1. A rule about what a person may do goes in `workflow.decide`. A rule about reportability or the draft goes in `agents.assess` or `agents.draft`. Nowhere else.
2. An incident's data is modified only through `db.change`. `CREATE` and `CLAIM` are the only other statements that write to `incidents`.
3. `events` is only ever inserted into.
4. A shape that enters the system is defined once, in `models.py`.
5. A field added to `Details` after go-live is optional, and code reads it with `.get()`, because older rows do not have it.
6. No new file, table, column, route, dependency, parameter or config value unless a requirement cannot be met without it. Say which requirement.
7. No wrappers, base classes, service layers, repositories, util modules or `__init__` re-exports.
8. No function that is called from one place and is shorter than its call site would be.
9. No optional parameter that no caller passes. No default that no caller relies on.
10. No docstring that repeats the signature. One line of "why" at most.
11. No try/except that only logs and re-raises. Catch only where the handling differs.
12. New logic with a branch gets one line in `tests/test_workflow.py` or one assertion in `tests/test_end_to_end.py`.
13. Nothing may be kept in process memory that a second replica would need.
14. A known limit is marked `# shortcut: <limit>, <when to upgrade>`.
15. Before adding code, look for something to delete that makes the addition unnecessary.
16. Run `tests/test_end_to_end.py` only against a scratch database. It empties the database it is pointed at, and refuses one without "test" in its name.

---

## 11. Behaviour that differs from the old system

- A failed redraft stays in `drafting` with the error shown and a Retry button. The old code returned it to 1LOD silently.
- Anyone can retry. The old code allowed only 1LOD.
- A deleted comment is removed. Its text survives in the event that created it.
- The date of occurrence must be readable: the impact start time must contain a `YYYY-MM-DD` date.
- An action taken while an agent is working restarts that agent step.
- A redraft copies the seven factual fields from the incident again.
- A stored prompt-version number is replaced by the model name and prompt id on each agent event.

---

## 12. Known limits

- **No auth.** Anyone can send any `X-Role`. Acceptable for the POC only. SSO must replace the header before real users or real incident data. Until then an event records a role, not a person, and "the comment's author" means anyone with that role.
- **`events` is append-only by convention.** To enforce it, run the app under a database role that has only `INSERT` and `SELECT` on `events`, and apply the schema under the owner. That needs two roles set up in OCP.
- **The evaluation suite is not rebuilt, and the prompts are edited on the way over.** All 37 tests fake the model, so they prove the plumbing, not the answers. Closed incidents do hold the agent's assessment beside the final human decision, but the reviewers saw the model's answer first, so that is a biased measure. Before go-live, run the old evaluation incidents through `agents.assess` and compare with the old results.
- **Rules that skip the model** (location, P1) leave no model answer to compare with.
- **A redraft returns all six prose fields.** A human's edits survive only as far as the model follows the "verbatim" instruction. The Diff against `previous_draft` shows every change, and 1LOD must read it before approving.
- **The location rule matches words** (decision 6).
- **A MIMT edit after the first draft** reaches the notification only at the next redraft, which needs an open comment. Until then a LOD can edit the fact in the draft directly.
- **A failed step waits for a person.** Nothing alerts on `error`. Add an alert on `SELECT count(*) FROM incidents WHERE error IS NOT NULL` when the system has an on-call owner.
- **An action during a step costs one extra model call**, because the step runs again.
- **No deadline is tracked.** The system records when things happened. It does not know when a notification is due, and it does not record that one was filed.
- **Request size is not limited by the app**, and a comment's `anchor` is stored as sent. Set a body limit on the OCP route.
- **Month boundaries** use the database session's time zone. Set it deliberately.
- **`events` stores a full snapshot** of whichever column changed. Fine for review threads of tens of comments; revisit if they reach hundreds.
- **A dashboard over a long range** is one call per month.
- **Schema changes.** `schema.sql` handles new tables and indexes only. Add a migration tool at the first change to a table that holds production data. That includes a new status, because of the `CHECK` constraint. For JSON fields, rule 5 in section 10 applies.
- **Gateway networking.** The old client ignored proxy environment variables, had TLS verification off, and called `rbc_security` to install corporate certificates. `llm.py` verifies TLS and uses the SDK defaults. Step 0 of the build order checks this.
- **CORS** is not configured. Add the middleware only if the UI is served from another origin.

---

## 13. Build order

0. **Before any code, remove the two unknowns.**
   - From an OCP pod, make one structured-output call to the gateway with a two-field schema. That proves TLS, the proxy and JSON-schema `response_format` in one go. If the gateway rejects the schema, `llm.ask` asks for a JSON object and validates it with `schema.model_validate_json`; nothing outside `llm.py` changes.
   - Read `ocp/`: the start command, port, environment variable names and probe paths. Match them. Add a health route only if a probe needs one.
1. `schema.sql`, `db.py`. Create a scratch database named `anchor_test`. Load `apps` into the dev database.
2. `models.py`, `workflow.py`, `tests/test_workflow.py`. Green.
3. `llm.py`, and the prompts carried over (section 6).
4. `agents.py`, `api.py`, a stub `leanix.py`, root `main.py`. `tests/test_end_to_end.py` green against `anchor_test`, never the dev database.
5. `leanix.py` ported.
6. The UI changes (section 5).
7. Phase 2, the ServiceNow pull: one file of about 35 lines that polls ServiceNow and inserts with `ON CONFLICT DO NOTHING`. A pulled incident is incomplete, so it adds one status, `mimt`, and one action, `submit`. Not designed further until the integration path is known: REST access, a service account, which incidents count, and the field list.

---

## Appendix: reference implementation

#### `backend/schema.sql`
```sql
SELECT pg_advisory_xact_lock(2026);  -- replicas that start together apply the schema one at a time; the key is arbitrary

CREATE TABLE IF NOT EXISTS incidents (
  number     text PRIMARY KEY,                   -- ServiceNow INC number
  status     text NOT NULL DEFAULT 'assessing' CHECK (status IN ('assessing', 'drafting', 'lod1', 'lod2', 'closed')),
  reportable boolean,                            -- current decision; NULL until assessed
  details    jsonb NOT NULL,                     -- intake fields (models.Details)
  assessment jsonb,                              -- models.Assessment, or {"rule": "..."} when a rule decided
  draft      jsonb,                              -- the 13 notification template fields
  comments   jsonb NOT NULL DEFAULT '[]',        -- [{id, role, text, anchor, resolved, at}]
  error      text,                               -- set when an agent step failed; cleared by retry
  claimed_at timestamptz,                        -- a worker's lease on the agent step; any change to the incident releases it
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS incidents_open ON incidents (created_at) WHERE status <> 'closed';

CREATE TABLE IF NOT EXISTS events (              -- only ever inserted into: audit trail, activity log, draft history
  id     bigserial PRIMARY KEY,
  number text NOT NULL REFERENCES incidents,
  at     timestamptz NOT NULL DEFAULT now(),
  role   text NOT NULL,                          -- mimt | lod1 | lod2 | agent
  action text NOT NULL,
  data   jsonb NOT NULL                          -- the columns this action set, plus an optional note
);
CREATE INDEX IF NOT EXISTS events_number ON events (number, id);
CREATE INDEX IF NOT EXISTS events_closed ON events (at) WHERE data->>'status' = 'closed';

CREATE TABLE IF NOT EXISTS apps (                -- CUSO application catalogue, read-only
  code text PRIMARY KEY,
  name text NOT NULL,
  data jsonb NOT NULL
);
```

#### `backend/models.py`
```python
"""Every shape that enters the system: the intake form, the create request and the model's answers."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Role = Literal["mimt", "lod1", "lod2"]  # shortcut: the UI picks the role, no auth; replace with SSO identity before real users
Text = Field(min_length=1)
DATE = r"\d{4}-\d{2}-\d{2}"
WHEN_RESOLVED = ("change_in_priority_and_details", "incident_created_time", "impact_duration", "incident_closed_time",
                 "change_related", "resolving_group", "root_cause")


class Details(BaseModel):
    """The intake form. Times stay free text, as ServiceNow gives them."""
    model_config = ConfigDict(extra="forbid")
    incident_title: str = Text
    incident_type: Literal["Degradation", "Outage", "Resolved", "Restored"]
    incident_status: Literal["Open", "In Progress", "Resolved"]  # the ServiceNow status, not the workflow status
    priority: str = Text
    legal_entity: str = Text
    location: str = Text
    impacted_applications: str = Text
    incident_description: str = Text
    business_impact: str = Text
    incident_manager: str = Text
    incident_impact_start_time: str = Field(pattern=DATE)  # the draft's date of occurrence is read from it
    change_in_priority_and_details: str | None = None
    incident_created_time: str | None = None
    impact_duration: str | None = None
    incident_closed_time: str | None = None
    change_related: str | None = None
    resolving_group: str | None = None
    root_cause: str | None = None
    management_actions: str | None = None
    pir: str | None = None
    incident_executive_lead_name: str | None = None
    incident_executive_lead_contact: str | None = None
    app_codes: list[str] = []  # catalogue codes of the impacted applications, from the LeanIX lookup

    @model_validator(mode="after")
    def resolved_needs_every_field(self):
        missing = [f for f in WHEN_RESOLVED if not getattr(self, f)]
        if self.incident_status == "Resolved" and missing:
            raise ValueError(f"a Resolved incident also needs: {', '.join(missing)}")
        return self


class NewIncident(BaseModel):
    number: str = Field(pattern=r"^INC\d{1,47}$")  # 50 characters at most, as in the old system
    details: Details


class Criterion(BaseModel):
    explanation: str  # written before the verdict so the model reasons first
    met: bool
    confidence: Literal["High", "Medium", "Low"]


class Assessment(BaseModel):
    data_system_impact: Criterion             # Q1
    operational_impact: Criterion             # Q2
    financial_reputational_impact: Criterion  # Q3
    systemic_risk: Criterion                  # Q4


class Prose(BaseModel):
    """The six template fields the drafting agent writes. Descriptions are its instructions."""
    title: str = Field(description="Concise, formal, subject-line style: what happened and the cause if relevant. No incident number.")
    current_status: str = Field(description="One timestamp: 'Service Restored as of <time and zone>' or 'In Progress as of <time and zone>'.")
    description: str = Field(description="What happened, timeline, scope, how it was first detected, named systems, times with zones.")
    impact: str = Field(description="Two to four consolidated bullets, about 100 words, grouped by function, neutral wording.")
    management_actions: str = Field(description="Three to five past-tense bullets, about 100 words. Never fabricate.")
    root_cause: str = Field(description="One to three sentences from the source data, or a 'TBC: ...' placeholder.")
```

#### `backend/workflow.py`
```python
"""Every business rule for changing an incident. Pure: no DB, no LLM."""
from datetime import datetime, timezone
from uuid import uuid4

from backend.models import Details

NEXT = {"lod1": "lod2", "lod2": "closed"}  # who gets the ticket after an approval


def decide(inc: dict, role: str, action: str, body: dict) -> dict:
    """Return the columns this action sets, or raise PermissionError."""
    status, reportable, comments = inc["status"], inc["reportable"], inc["comments"]
    reviewer = role in NEXT               # either LOD comments and rejects, whoever holds the ticket
    holder = reviewer and role == status  # only the LOD holding the ticket approves, edits the draft, overrides or sends back
    text, note = (str(body.get(k, "")).strip() for k in ("text", "note"))

    def need(ok):
        if not ok:
            raise PermissionError(f"{role} cannot {action} while status is {status}")

    need(len(text) <= 5000 and len(note) <= 5000)

    def amend(allowed, patch):
        """Change one comment, or delete it when patch is None."""
        i = next((i for i, c in enumerate(comments) if c["id"] == body.get("id") and allowed(c)), None)
        need(reviewer and i is not None)
        return {"comments": comments[:i] + ([comments[i] | patch] if patch else []) + comments[i + 1:]}

    def own_open(c):
        return c["role"] == role and not c["resolved"]

    match action:
        case "edit" if role == "mimt":
            need(status != "closed")
            return {"details": Details.model_validate(inc["details"] | body).model_dump()}
        case "edit":
            need(holder and inc["draft"] is not None and body.keys() <= inc["draft"].keys()
                 and all(isinstance(v, str) for v in body.values()))
            return {"draft": inc["draft"] | body}
        case "approve":
            need(holder)
            return {"status": NEXT[status]}
        case "reject":  # 1LOD's rejection waits for 2LOD; 2LOD's closes. Allowed while an agent works: its result is then discarded
            # refused when it would change nothing: already not reportable and already where this rejection would send it
            need(reviewer and status != "closed" and note and (reportable is not False or status != NEXT[role]))
            return {"reportable": False, "status": NEXT[role], "error": None}
        case "override":
            need(holder and reportable is False and note)
            return {"reportable": True, "status": "lod1" if inc["draft"] else "drafting"}
        case "redraft":
            need(holder and role == "lod1" and reportable and not all(c["resolved"] for c in comments))
            return {"status": "drafting"}
        case "return":
            need(holder and role == "lod2" and reportable)
            return {"status": "lod1"}
        case "retry":
            need(inc["error"])
            return {"error": None}
        case "comment":
            need(reviewer and text)
            new = {"id": uuid4().hex, "role": role, "text": text, "anchor": body.get("anchor"),
                   "resolved": False, "at": datetime.now(timezone.utc).isoformat()}
            return {"comments": comments + [new]}
        case "edit_comment":
            need(text)
            return amend(own_open, {"text": text})
        case "delete_comment":
            return amend(own_open, None)
        case "resolve":
            return amend(lambda c: not c["resolved"], {"resolved": True})
        case "reopen":
            return amend(lambda c: c["resolved"], {"resolved": False})
    raise PermissionError(f"unknown action {action}")
```

#### `backend/db.py`
```python
"""Postgres access. change() is the only way an incident's data is modified after it is created."""
import os
from pathlib import Path

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

# the pool's default of 4 connections is enough: each is held for one short transaction, never during a model call
pool = ConnectionPool(os.environ["DATABASE_URL"], kwargs={"row_factory": dict_row}, open=False)
COLUMNS = ("status", "reportable", "details", "assessment", "draft", "comments", "error")


def init():
    pool.open()
    with pool.connection() as c:
        c.execute(Path(__file__).with_name("schema.sql").read_text())


def query(sql: str, *args) -> list[dict]:
    with pool.connection() as c:
        return c.execute(sql, args).fetchall()


def change(number: str, role: str, action: str, decide, note=None) -> dict | None:
    """Lock the row, ask decide(row) what to set, write it and log it, all in one transaction. None if the incident does not exist."""
    with pool.connection() as c:
        inc = c.execute("SELECT * FROM incidents WHERE number = %s FOR UPDATE", [number]).fetchone()
        changes = inc and decide(inc)
        if not changes:
            return inc  # nothing to change, so nothing is written or logged, and a worker's lease is left alone
        inc |= changes
        c.execute(f"UPDATE incidents SET claimed_at = NULL, {', '.join(f'{k} = %s' for k in COLUMNS)} WHERE number = %s",
                  [*(Jsonb(v) if isinstance(v, (dict, list)) else v for v in map(inc.get, COLUMNS)), number])
        c.execute("INSERT INTO events (number, role, action, data) VALUES (%s, %s, %s, %s)",
                  [number, role, action, Jsonb(changes | ({"note": note} if note else {}))])
        return inc
```

#### `backend/llm.py`
```python
"""The LLM gateway: one structured call."""
import hashlib
import json
import os
from pathlib import Path

from openai import OpenAI
from pydantic import BaseModel

client = OpenAI(api_key=os.environ["LLM_API_KEY"], base_url=os.environ["LLM_BASE_URL"], timeout=120)
PROMPTS = Path(__file__).with_name("prompts")


def ask(prompt: str, inputs: dict, schema: type[BaseModel]) -> tuple[BaseModel, str]:
    """Answer inputs under prompts/<prompt>.md. Also returns which model and prompt answered, for the audit trail."""
    system, model = (PROMPTS / f"{prompt}.md").read_bytes(), os.environ["LLM_MODEL"]
    message = client.beta.chat.completions.parse(
        model=model, response_format=schema,
        messages=[{"role": "system", "content": system.decode()}, {"role": "user", "content": json.dumps(inputs)}],
    ).choices[0].message
    if message.parsed is None:
        raise ValueError(f"the model returned no {schema.__name__}: {message.refusal}")
    # the prompt is named by its git blob id, so `git log --find-object=<id>` finds the commit that wrote it
    return message.parsed, f"{model}, prompt {hashlib.sha1(b'blob %d\0' % len(system) + system).hexdigest()[:12]}"
```

#### `backend/agents.py`
```python
"""The agent steps and the workers that run them. A step takes an incident row and returns the columns to set."""
import logging
import re
import time

from backend import db, llm
from backend.models import DATE, Assessment, Prose

UNKNOWN_LOCATIONS = {"no data found", "unknown", "n/a", "na", "none", "tbd", "tbc"}
US_OR_GLOBAL = re.compile(r"\b(united states|usa?|global)\b")
P1 = re.compile(r"\s*(p|priority\s*)?1(?!\d)", re.I)  # "1 - Critical", "P1" and "Priority 1", but not "10"
CLAIM = """
UPDATE incidents SET claimed_at = now() WHERE number = (
    SELECT number FROM incidents
    WHERE status = ANY(%s) AND error IS NULL AND (claimed_at IS NULL OR claimed_at < now() - interval '10 minutes')
    ORDER BY created_at LIMIT 1 FOR UPDATE SKIP LOCKED)
RETURNING *"""  # the lease outlasts the slowest model call: 3 attempts of 120 seconds


def assessed(assessment: dict, reportable: bool) -> dict:
    return {"assessment": assessment, "reportable": reportable, "status": "drafting" if reportable else "lod1"}


def assess(inc: dict) -> dict:
    d = inc["details"]
    location = d["location"].lower().replace(".", "").strip()  # "U.S." reads as "us"
    if location not in UNKNOWN_LOCATIONS and not US_OR_GLOBAL.search(location):
        return assessed({"rule": "Incident location is not United States or Global"}, False)
    if P1.match(d["priority"]):
        return assessed({"rule": "P1 incidents are always reportable"}, True)
    apps = db.query("SELECT data FROM apps WHERE code = ANY(%s)", d["app_codes"])
    a, by = llm.ask("assessment", {"incident": d, "applications": apps}, Assessment)
    # the decision tree: Q1 is the gate, then any one of Q2 to Q4
    return assessed(a.model_dump(), a.data_system_impact.met and (
        a.operational_impact.met or a.financial_reputational_impact.met or a.systemic_risk.met)) | {"note": by}


def draft(inc: dict) -> dict:
    d = inc["details"]
    prose, by = llm.ask("drafting", {
        "incident": d, "assessment": inc["assessment"], "current_draft": inc["draft"],
        "comments_to_address": [c for c in inc["comments"] if not c["resolved"]]}, Prose)
    facts = {  # copied from the incident on every draft, so a redraft picks up MIMT's edits
        "date_of_occurrence": re.search(DATE, d["incident_impact_start_time"])[0],
        "type": d["incident_type"],
        "legal_entity": d["legal_entity"],
        "priority_rating": re.sub(r"^\s*P?(\d+)\s*[-–]\s*", r"P\1 – ", d["priority"], flags=re.I),
        "pir": d["pir"] or "TBC",
        "incident_executive_lead_name": d["incident_executive_lead_name"] or "TBC",
        "incident_executive_lead_contact": d["incident_executive_lead_contact"] or "TBC",
    }
    return {"draft": facts | prose.model_dump(), "status": "lod1", "note": by}


STEPS = {"assessing": assess, "drafting": draft}  # a status listed here belongs to an agent, not a person


def work():
    """One worker. Run as many as needed, in as many replicas as needed: the claim gives each incident to one."""
    while True:
        try:
            claimed = db.query(CLAIM, list(STEPS))
            if not claimed:
                time.sleep(2)
                continue
            inc = claimed[0]
            step = inc["status"]
            try:
                result = STEPS[step](inc)  # the LLM call holds no lock, so people can still comment or reject
            except Exception as e:
                logging.exception("%s failed for %s", step, inc["number"])
                result = {"error": str(e)}
            # applied only while this worker still holds the lease. Any change made to the incident since the claim
            # released it, so this result is dropped and, if the step is still due, a worker runs it on the new row.
            db.change(inc["number"], "agent", step, lambda now: result if now["claimed_at"] == inc["claimed_at"] else {})
        except Exception:
            logging.exception("worker")  # database unreachable: keep the worker alive
            time.sleep(2)
```

#### `backend/api.py`
```python
"""HTTP surface. No business rules here: they live in workflow.decide."""
import threading
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from backend import agents, db, leanix
from backend.models import NewIncident, Role
from backend.workflow import decide

CREATE = """
WITH i AS (INSERT INTO incidents (number, details) VALUES (%s, %s) ON CONFLICT DO NOTHING RETURNING *),
     e AS (INSERT INTO events (number, role, action, data) SELECT number, 'mimt', 'create', jsonb_build_object('details', details) FROM i)
SELECT * FROM i"""
DETAIL = """
SELECT i.*,
  (SELECT jsonb_agg(jsonb_build_object('at', at, 'role', role, 'action', action, 'note', data->'note', 'status', data->'status') ORDER BY id)
   FROM events WHERE number = i.number) AS events,
  (SELECT data->'draft' FROM events WHERE number = i.number AND data ? 'draft' ORDER BY id DESC LIMIT 1 OFFSET 1) AS previous_draft
FROM incidents i WHERE number = %s"""
CLOSED_IN = """
SELECT i.*, e.at AS closed_at FROM events e JOIN incidents i USING (number)
WHERE e.data->>'status' = 'closed' AND e.at >= %s::date AND e.at < %s::date + interval '1 month' ORDER BY e.at"""


@asynccontextmanager
async def lifespan(_):
    db.init()
    for _ in range(2):  # agent steps running at once in this replica; a step is one model call, so 2 is ample
        threading.Thread(target=agents.work, daemon=True).start()
    yield
    db.pool.close()


app = FastAPI(lifespan=lifespan)
for exc, code in {PermissionError: 403, ValidationError: 422}.items():
    app.add_exception_handler(exc, lambda _, e, code=code: JSONResponse({"detail": str(e)}, code))


@app.post("/api/incidents", status_code=201)
def create_incident(new: NewIncident, x_role: Literal["mimt"] = Header()):
    rows = db.query(CREATE, new.number, db.Jsonb(new.details.model_dump()))
    if not rows:
        raise HTTPException(409, f"{new.number} already exists")
    return rows[0]  # status is 'assessing': a worker picks it up


@app.get("/api/incidents")
def list_incidents(closed: str | None = Query(None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$")):
    """Every open incident, or the incidents closed in the given YYYY-MM. Both are bounded, so neither needs paging."""
    if closed:
        return db.query(CLOSED_IN, f"{closed}-01", f"{closed}-01")
    return db.query("SELECT * FROM incidents WHERE status <> 'closed' ORDER BY created_at DESC")


@app.get("/api/incidents/{number}")
def get_incident(number: str):
    rows = db.query(DETAIL, number)
    if not rows:
        raise HTTPException(404, f"no incident {number}")
    return rows[0]


@app.post("/api/incidents/{number}/{action}")
def act(number: str, action: str, x_role: Role = Header(), body: dict = {}):
    inc = db.change(number, x_role, action, lambda inc: decide(inc, x_role, action, body), body.get("note"))
    if not inc:
        raise HTTPException(404, f"no incident {number}")
    return inc


@app.get("/api/apps/{code}")
def get_app(code: str):
    return leanix.lookup(code) or JSONResponse({"detail": f"no application {code}"}, 404)
```

#### `tests/test_workflow.py`
```python
import pytest
from backend.workflow import decide

D = {"incident_title": "t", "incident_type": "Outage", "incident_status": "Open", "priority": "2 - High", "legal_entity": "CNB",
     "location": "United States", "impacted_applications": "a", "incident_description": "d", "business_impact": "b",
     "incident_manager": "m", "incident_impact_start_time": "2026-11-09 07:24 PT"}
DRAFT = {"title": "t", "impact": "i"}
C1 = {"id": "c1", "role": "lod1", "text": "x", "resolved": False}
def inc(status, reportable=True, **kw):
    return {"status": status, "reportable": reportable, "details": D, "draft": DRAFT, "comments": [], "error": None} | kw

def test_reportable_path():
    assert decide(inc("lod1"), "lod1", "approve", {}) == {"status": "lod2"}
    assert decide(inc("lod2"), "lod2", "approve", {}) == {"status": "closed"}
    assert decide(inc("lod2"), "lod2", "return", {}) == {"status": "lod1"}
    assert decide(inc("lod1", comments=[C1]), "lod1", "redraft", {}) == {"status": "drafting"}
    assert decide(inc("lod1"), "lod1", "edit", {"title": "x"}) == {"draft": {"title": "x", "impact": "i"}}

def test_not_reportable_path():
    nr = inc("lod1", False, draft=None)
    assert decide(nr, "lod1", "approve", {}) == {"status": "lod2"}                       # 1LOD confirms, 2LOD still has to
    assert decide(nr | {"status": "lod2"}, "lod2", "approve", {}) == {"status": "closed"}
    assert decide(nr, "lod1", "override", {"note": "why"}) == {"reportable": True, "status": "drafting"}
    assert decide(nr | {"status": "lod2"}, "lod2", "override", {"note": "why"}) == {"reportable": True, "status": "drafting"}
    assert decide(inc("lod2", False), "lod2", "override", {"note": "why"}) == {"reportable": True, "status": "lod1"}  # a draft already exists

def test_reject_from_anywhere():
    gone = {"reportable": False, "error": None}
    assert decide(inc("lod1"), "lod1", "reject", {"note": "why"}) == gone | {"status": "lod2"}     # waits for 2LOD
    assert decide(inc("lod1"), "lod2", "reject", {"note": "why"}) == gone | {"status": "closed"}   # 2LOD is final, even off-turn
    assert decide(inc("assessing", None, draft=None), "lod1", "reject", {"note": "why"}) == gone | {"status": "lod2"}
    assert decide(inc("drafting", error="boom"), "lod2", "reject", {"note": "why"}) == gone | {"status": "closed"}

def test_mimt_updates_details():
    assert decide(inc("lod1"), "mimt", "edit", {"priority": "1 - Critical"})["details"]["priority"] == "1 - Critical"
    with pytest.raises(ValueError, match="root_cause"):
        decide(inc("lod1"), "mimt", "edit", {"incident_status": "Resolved"})                # Resolved needs every field
    with pytest.raises(ValueError):
        decide(inc("lod1"), "mimt", "edit", {"status": "closed"})                           # unknown field

def test_comments():
    i = inc("lod1")
    c = decide(i, "lod2", "comment", {"text": " more detail "})["comments"]                 # 2LOD comments before it holds the ticket
    assert (c[0]["role"], c[0]["text"], c[0]["resolved"]) == ("lod2", "more detail", False)
    i, cid = i | {"comments": c}, {"id": c[0]["id"]}
    assert decide(i, "lod2", "edit_comment", cid | {"text": "new"})["comments"][0]["text"] == "new"
    resolved = decide(i, "lod1", "resolve", cid)["comments"]                                # either role resolves
    assert resolved[0]["resolved"]
    assert not decide(i | {"comments": resolved}, "lod2", "reopen", cid)["comments"][0]["resolved"]
    assert decide(i, "lod2", "delete_comment", cid) == {"comments": []}
    assert decide(inc("closed"), "lod1", "comment", {"text": "x"})["comments"]              # comments ignore the workflow stage

@pytest.mark.parametrize("i, role, action, body", [
    (inc("lod2"), "lod1", "edit", {"title": "x"}),                          # not the holder
    (inc("lod1"), "lod1", "edit", {"status": "closed"}),                    # unknown draft field
    (inc("lod1"), "lod1", "edit", {"title": 5}),                            # a draft field is text
    (inc("lod1"), "mimt", "approve", {}),                                   # only a LOD ever holds the ticket
    (inc("closed"), "mimt", "edit", {"priority": "1"}),
    (inc("lod1"), "lod1", "redraft", {}),                                   # no open comment
    (inc("lod2", comments=[C1]), "lod2", "redraft", {}),                    # 2LOD cannot redraft
    (inc("lod1"), "lod1", "reject", {}),                                    # reason required
    (inc("lod1"), "lod1", "reject", {"note": "x" * 5001}),
    (inc("lod2", False), "lod1", "reject", {"note": "why"}),                # already waiting for 2LOD
    (inc("closed", False), "lod2", "reject", {"note": "why"}),
    (inc("lod1"), "mimt", "reject", {"note": "why"}),
    (inc("lod1"), "lod1", "override", {"note": "why"}),                     # already reportable
    (inc("lod1", False), "lod2", "override", {"note": "why"}),              # not the holder
    (inc("lod2", False), "lod2", "return", {}),                             # not-reportable is approved or overridden
    (inc("drafting"), "lod1", "approve", {}),                               # the agent holds it
    (inc("lod1"), "lod1", "retry", {}),                                     # nothing failed
    (inc("lod1"), "mimt", "comment", {"text": "x"}),
    (inc("lod1"), "lod1", "comment", {"text": "  "}),
    (inc("lod1"), "lod1", "comment", {"text": "x" * 5001}),
    (inc("lod1", comments=[C1]), "lod2", "edit_comment", {"id": "c1", "text": "x"}),   # not the author
    (inc("lod1", comments=[C1]), "lod2", "delete_comment", {"id": "c1"}),
    (inc("lod1", comments=[C1 | {"resolved": True}]), "lod1", "delete_comment", {"id": "c1"}),  # resolved comments are kept
    (inc("lod1", comments=[C1]), "lod1", "reopen", {"id": "c1"}),                      # not resolved
    (inc("lod1", comments=[C1]), "lod1", "resolve", {"id": "nope"}),
    (inc("lod1"), "lod1", "launch", {}),
])
def test_refused(i, role, action, body):
    with pytest.raises(PermissionError):
        decide(i, role, action, body)
```

#### `tests/test_end_to_end.py`
```python
"""The whole backend against a real Postgres, with only the model and LeanIX faked. It empties the database it is pointed at."""
import json
import os
import subprocess
import threading
import time
from types import SimpleNamespace as NS

os.environ.setdefault("LLM_API_KEY", "test")
os.environ.setdefault("LLM_BASE_URL", "http://unused")
os.environ.setdefault("LLM_MODEL", "test")

import pytest
from fastapi.testclient import TestClient
from psycopg.conninfo import conninfo_to_dict

assert "test" in conninfo_to_dict(os.environ["DATABASE_URL"])["dbname"], "refusing to run on a database without 'test' in its name"

from backend import agents, api, db, leanix, llm
from backend.models import Assessment, Prose
from tests.test_workflow import D

CALLS = []
NO = {"explanation": "e", "met": False, "confidence": "High"}
YES = NO | {"met": True}
REAL_ASK = llm.ask


def fake_ask(prompt, inputs, schema):
    CALLS.append(schema.__name__)
    user = json.dumps(inputs)
    if "FAIL" in user:
        raise RuntimeError("gateway down")
    time.sleep(1.5 if "SLOW" in user else 0.3)  # long enough for two workers to race for the same incident
    if schema is Assessment:
        q1 = NO if "Q1NO" in user else YES
        return Assessment(data_system_impact=q1, operational_impact=YES, financial_reputational_impact=NO, systemic_risk=NO), "fake"
    return Prose(title=f"T{CALLS.count('Prose')}", current_status="S", description=f"{len(inputs['comments_to_address'])} comments",
                 impact="I", management_actions="M", root_cause="R"), "fake"


@pytest.fixture(scope="module")
def c():
    llm.ask = fake_ask
    leanix.lookup = lambda code: {"code": code} if code == "ABC0" else None
    with TestClient(api.app) as client:
        with db.pool.connection() as conn:
            conn.execute("TRUNCATE incidents, events, apps")
        yield client


def H(role): return {"X-Role": role}
def create(c, n, **d): return c.post("/api/incidents", json={"number": n, "details": D | d}, headers=H("mimt"))
def act(c, n, role, action, **body): return c.post(f"/api/incidents/{n}/{action}", json=body, headers=H(role))
def wait(c, n, status):
    for _ in range(100):
        inc = c.get(f"/api/incidents/{n}").json()
        if inc["status"] == status or inc["error"]:
            return inc
        time.sleep(0.1)
    raise AssertionError(f"{n} never reached {status}: {inc['status']}")


def test_ask_names_the_model_and_prompt():
    message = NS(parsed=Prose(title="t", current_status="s", description="d", impact="i", management_actions="m", root_cause="r"))
    llm.client = NS(beta=NS(chat=NS(completions=NS(parse=lambda **_: NS(choices=[NS(message=message)])))))
    blob = subprocess.run(["git", "hash-object", llm.PROMPTS / "drafting.md"], capture_output=True, text=True).stdout
    assert REAL_ASK("drafting", {}, Prose) == (message.parsed, f"test, prompt {blob[:12]}")


def test_reportable_straight_through(c):
    assert create(c, "INC1").json()["status"] == "assessing"
    assert create(c, "INC1").status_code == 409
    assert create(c, "BAD1").status_code == 422
    assert create(c, "INC9", incident_status="Resolved").status_code == 422      # Resolved needs every field
    assert c.post("/api/incidents", json={"number": "INC9", "details": D}, headers=H("lod1")).status_code == 422
    inc = wait(c, "INC1", "lod1")
    assert inc["reportable"] and inc["draft"]["priority_rating"] == "P2 – High" and inc["draft"]["date_of_occurrence"] == "2026-11-09"
    assert inc["draft"]["pir"] == "TBC" and inc["previous_draft"] is None
    assert act(c, "INC1", "lod2", "approve").status_code == 403
    assert act(c, "NOPE", "lod1", "approve").status_code == 404 and c.get("/api/incidents/NOPE").status_code == 404
    cid = act(c, "INC1", "lod2", "comment", text="add detail").json()["comments"][0]["id"]
    assert act(c, "INC1", "lod1", "edit", title="Edited", legal_entity="Edited").json()["draft"]["title"] == "Edited"
    assert act(c, "INC1", "mimt", "edit", legal_entity="RBC", priority="p3 - Moderate").json()["draft"]["legal_entity"] == "Edited"
    assert act(c, "INC1", "lod1", "redraft").json()["status"] == "drafting"
    inc = wait(c, "INC1", "lod1")
    assert inc["draft"]["title"] == "T2" and inc["previous_draft"]["title"] == "Edited"   # the diff's two sides
    assert (inc["draft"]["legal_entity"], inc["draft"]["priority_rating"]) == ("RBC", "P3 – Moderate")  # a redraft re-copies the facts
    assert inc["reportable"] and len(inc["assessment"]) == 4                               # MIMT's edit re-assessed nothing
    assert not inc["comments"][0]["resolved"]                                              # never auto-resolved
    act(c, "INC1", "lod1", "resolve", id=cid)
    assert c.post("/api/incidents/INC1/approve", headers=H("lod1")).json()["status"] == "lod2"   # an action needs no body
    assert act(c, "INC1", "lod2", "approve").json()["status"] == "closed"
    inc = c.get("/api/incidents/INC1").json()
    assert [e["action"] for e in inc["events"]] == ["create", "assessing", "drafting", "comment", "edit", "edit", "redraft", "drafting",
                                                    "resolve", "approve", "approve"]
    assert inc["events"][-1]["status"] == "closed" and (inc["events"][1]["role"], inc["events"][1]["note"]) == ("agent", "fake")
    month = time.strftime("%Y-%m")
    assert [i["number"] for i in c.get(f"/api/incidents?closed={month}").json()] == ["INC1"]
    assert c.get("/api/incidents?closed=1999-01").json() == [] and c.get("/api/incidents?closed=2026-13").status_code == 422
    assert "INC1" not in [i["number"] for i in c.get("/api/incidents").json()]


def test_rules_and_decision_tree(c):
    before = len(CALLS)
    create(c, "INC2", location="Canada", priority="1 - Critical")     # location rule runs before the P1 rule
    inc = wait(c, "INC2", "lod1")
    assert inc["reportable"] is False and inc["assessment"] == {"rule": "Incident location is not United States or Global"}
    create(c, "INC3", priority="P1")
    inc = wait(c, "INC3", "lod1")
    assert inc["reportable"] and inc["assessment"] == {"rule": "P1 incidents are always reportable"} and inc["draft"]["priority_rating"] == "P1"
    create(c, "INC30", location="New York, U.S.A.", priority="priority 1")   # other spellings of both rules
    assert wait(c, "INC30", "lod1")["assessment"] == {"rule": "P1 incidents are always reportable"}
    assert CALLS[before:] == ["Prose", "Prose"]                        # no rule called the assessment model
    create(c, "INC4", incident_description="Q1NO", location="no data found")   # unknown location still goes to the model
    inc = wait(c, "INC4", "lod1")
    assert inc["reportable"] is False and inc["assessment"]["operational_impact"]["met"] and inc["draft"] is None  # Q2 alone is not enough
    assert act(c, "INC4", "lod1", "approve").json()["status"] == "lod2"
    assert act(c, "INC4", "lod2", "override", note="it is").json()["status"] == "drafting"
    assert wait(c, "INC4", "lod1")["draft"]["title"]


def test_failure_retry_and_late_result(c):
    create(c, "INC5", incident_description="FAIL")
    inc = wait(c, "INC5", "never")
    assert inc["status"] == "assessing" and "gateway down" in inc["error"]
    assert act(c, "INC5", "mimt", "edit", incident_description="fixed").status_code == 200
    assert act(c, "INC5", "lod1", "retry").json()["error"] is None
    assert wait(c, "INC5", "lod1")["reportable"]
    create(c, "INC6")
    assert act(c, "INC6", "lod2", "reject", note="not ours").json()["status"] == "closed"   # rejected while the agent is working
    time.sleep(1.5)
    inc = c.get("/api/incidents/INC6").json()
    assert inc["status"] == "closed" and inc["reportable"] is False and inc["draft"] is None  # the late result changed nothing


def test_a_change_during_a_step_restarts_it(c):
    create(c, "INC7")
    wait(c, "INC7", "lod1")
    act(c, "INC7", "lod1", "comment", text="SLOW")
    act(c, "INC7", "lod1", "redraft")
    while not c.get("/api/incidents/INC7").json()["claimed_at"]:      # until a worker is inside the model call
        time.sleep(0.02)
    before = len(CALLS)
    act(c, "INC7", "lod2", "comment", text="one more")                # releases that worker's lease
    inc = wait(c, "INC7", "lod1")
    assert inc["draft"]["description"] == "2 comments" and len(CALLS) == before + 1   # the draft that won saw both comments
    assert [e["action"] for e in inc["events"]][-3:] == ["redraft", "comment", "drafting"]  # the first result left no trace


def test_each_step_runs_once_with_many_workers(c):
    extra = [threading.Thread(target=agents.work, daemon=True) for _ in range(6)]   # as if four replicas were running
    for t in extra:
        t.start()
    before = len(CALLS)
    for n in range(100, 112):
        create(c, f"INC{n}")
    for n in range(100, 112):
        assert wait(c, f"INC{n}", "lod1")["draft"]
    assert sorted(CALLS[before:]) == ["Assessment"] * 12 + ["Prose"] * 12
    assert c.get("/api/apps/ABC0").status_code == 200 and c.get("/api/apps/ZZZ9").status_code == 404
```
