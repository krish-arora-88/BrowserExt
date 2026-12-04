# Anchor AI backend v2: architecture plan

Revision 7. Built from scratch, UI kept. Section 0 is for everyone. Section 1 is the list of assumptions and open questions to take to the weekly touchpoint. Sections 2 to 13 are for engineers. The short build spec for the coding agent is `anchor-ai-backend-v2-spec.md`; this file holds the reasoning and the tested reference code.

**The whole backend:** one small service, 3 tables, 11 Python files, 5 routes, 2 LLM calls, 4 dependencies. Nine of the files are written and total 512 lines. Two are small and depend on RBC systems: `mailbox.py` and `leanix.py` (section 9). `schema.sql` is 34 lines.

**Built to change.** Every business assumption is one line in `backend/policy.py`. When the business answers a question, that line changes and the tests are run. Section 1 lists each assumption beside its line.

**What has been run:** the appendix code passes 52 tests against a real Postgres 16 with only the model, the mailbox and LeanIX faked. Three of them change policy lines and check that the behaviour follows. It has not been run against a real ServiceNow email, the mailbox, the RBC LLM gateway, LeanIX or OCP.

---

## 0. The workflow in plain words

1. **ServiceNow emails the Anchor AI mailbox** whenever a major incident is opened or updated.
2. **The first email for an incident creates it.** Fixed rules read the email. No AI is involved, so the same email always produces the same incident.
3. **The assessment agent decides: reportable or not reportable.** A known location outside the US that is not Global is not reportable by rule. A P1 is reportable by rule; the AI still assesses it, and if it finds no impact the incident is flagged red for 1LOD. Everything else is decided by the AI's answers to the four FRB questions (second diagram).
4. **The drafting agent drafts the notification for every incident, reportable or not.**
5. **After the two agents the workflow splits in two.**
   - **Not reportable:** 1LOD reviews the not-reportable decision, then 2LOD does. Each approves it or overrides it. There is no re-drafting or sending back on this path. When 2LOD approves, the incident is closed as not reportable.
   - **Reportable:** 1LOD reviews the draft, then 2LOD does. 1LOD can ask for a re-draft with comments from both LODs, and 2LOD can send it back to 1LOD. When 2LOD approves, it goes to Reg Relations.
6. **A reviewer can move an incident to the other path.** An override makes a not-reportable incident reportable and sends it to 1LOD's draft review; the draft is already there. A rejection makes a reportable incident not reportable: by 1LOD it goes to 2LOD's review of that decision, by 2LOD it closes.
7. **Later emails never change the incident on their own.** Each appears as a change, with the old value beside the new one, and everyone who opens the incident sees it. The change is then accepted, dismissed or edited. Who does that is an open question; until it is answered the system lets MIMT do it. No one can approve while a change is waiting.
8. **After a change, re-running the assessment is optional.** It is never re-run automatically.

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 380, "nodeSpacing": 110, "rankSpacing": 75}}}%%
flowchart TD
    A(["ServiceNow e-mail arrives"]) --> B{"New incident<br/>number?"}
    B -- No --> U["Change waits:<br/>everyone sees old vs new"]
    U --> M["Change is accepted,<br/>dismissed or edited"]
    B -- Yes --> C["Incident created<br/>from the e-mail"]
    C --> AI["Assessment agent<br/>reportable or not reportable"]
    M -. "Re-run assessment<br/>(optional)" .-> AI
    AI --> D["Drafting agent<br/>drafts every incident,<br/>reportable or not"]
    D --> F{"Reportable?"}
    F -- No --> N1["1LOD reviews<br/>not-reportable decision"]
    F -- Yes --> L1["1LOD reviews draft"]
    N1 -. "1LOD overrides" .-> L1
    N1 -- Approve --> N2["2LOD reviews<br/>not-reportable decision"]
    L1 -- Approve --> L2["2LOD reviews draft"]
    L1 -. Reject .-> N2
    N2 -. "2LOD overrides" .-> L1
    L2 -. "Send back<br/>with comments" .-> L1
    L1 -. "Re-draft with comments<br/>from both LODs" .-> D
    N2 -- Approve --> RP(["Closed:<br/>not reportable"])
    L2 -. Reject .-> RP
    L2 -- Approve --> REG(["Send to Reg Relations"])
    RP ~~~ OQ
    REG ~~~ OQ["`**Open questions for business**
1. When a later e-mail changes an incident, who accepts, dismisses or edits the change: MIMT, or whoever holds the incident at that moment (1LOD or 2LOD)?
2. Who sends the notification to the regulators (FRB, OCC, ...): Reg Relations by hand, or Anchor AI by e-mail?
3. How do we record that it was sent, and sent right?
4. If ServiceNow updates arrive after sending, do we approve and send an updated notification?`"]

    classDef system fill:#dbe7fb,stroke:#4f7fd9,color:#1a3a73
    classDef ai fill:#ece9fd,stroke:#7f77dd,color:#3c3489
    classDef lod fill:#e1f5e6,stroke:#4c9a5f,color:#1d4a28
    classDef open fill:#fbf3cf,stroke:#c2a822,color:#5a4b05
    classDef done fill:#ffffff,stroke:#888888,color:#333333
    classDef question fill:#fff4e5,stroke:#d08a2a,color:#6b3d05,stroke-dasharray:5 4
    class A,B,C,U,F system
    class AI,D ai
    class L1,L2,N1,N2 lod
    class M open
    class REG,RP done
    class OQ question
```

How the assessment agent decides. The location and P1 checks are fixed rules and come first; the AI's answers decide everything else:

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 320}}}%%
flowchart TD
    S(["Incident reaches the<br/>assessment agent"]) --> LK{"Location<br/>known?"}
    LK -- No --> P{"Priority P1?"}
    LK -- Yes --> LU{"US or<br/>Global?"}
    LU -- Yes --> P
    P -- "Yes, by rule.<br/>AI still assesses it: red flag<br/>for 1LOD if it finds no impact" --> R["Reportable"]
    P -- No --> Q["AI answers the four FRB questions:<br/>Q1 data or system impact<br/>Q2 operational impact<br/>Q3 financial or reputational impact<br/>Q4 systemic risk"]
    Q --> D{"Q1 yes, and any<br/>of Q2 to Q4 yes?"}
    D -- Yes --> R
    D -- No --> NR["Not reportable"]
    LU -- "No, by rule" --> NR
    R --> DR(["Drafting agent drafts it either way,<br/>then 1LOD and 2LOD review"])
    NR --> DR

    classDef rule fill:#dbe7fb,stroke:#4f7fd9,color:#1a3a73
    classDef ai fill:#ece9fd,stroke:#7f77dd,color:#3c3489
    classDef yes fill:#e1f5e6,stroke:#4c9a5f,color:#1d4a28
    classDef no fill:#fbe9e7,stroke:#c0624a,color:#6b2414
    classDef done fill:#ffffff,stroke:#888888,color:#333333
    class LK,LU,P,D rule
    class Q ai
    class R yes
    class NR no
    class S,DR done
```

---

## 1. Assumptions and open questions

Work does not wait for answers. Each open point has a working assumption, the system is built on it, and the assumption is written so that a different answer is cheap to apply.

**How an answer becomes a change:** find the row below, change its line in `backend/policy.py`, run the tests, update the row. Rows marked "code" are not a policy line; their cost is stated.

### Open questions for the business

These four are the dashed box in the workflow diagram.

| # | Question | Working assumption | If the answer differs |
|---|---|---|---|
| 1 | When a later email changes an incident, who accepts, dismisses or edits the change: MIMT, or whoever holds the incident at that moment (1LOD or 2LOD)? | MIMT (A3, A4). MIMT works with the line of business; the LODs have less time for this. | "Whoever holds it": set `WHO["accept"]` and `WHO["dismiss"]` to the reviewers and add both to `MUST_HOLD`. Two lines, already covered by a test. |
| 2 | Who sends the approved notification to the regulators (FRB, OCC and others): Reg Relations by hand, or Anchor AI by email? | Reg Relations, by hand. Anchor AI sends nothing (A22). | Anchor AI sends: a third agent step, `sending`, after the last approval. About 25 lines and one status, plus outbound mail access and the regulator address list. |
| 3 | How do we record that it was sent, and sent correctly? | Not recorded. | If Anchor AI sends, the `sending` event records recipients and time. If Reg Relations sends, a `mark_sent` action: one `case`, one `WHO` row and a `reg` role. |
| 4 | If ServiceNow updates arrive after sending, do we approve and send an updated notification? | No. An email for a closed incident is logged and changes nothing (A21). | About 10 lines: the email fills `pending` on a closed incident, and an `update_notification` action sends it back to the drafting agent and through the reviewers. |

### Assumption register

| Id | Working assumption | Source | Line in `policy.py` |
|---|---|---|---|
| A1 | Two reviewers in order, 1LOD then 2LOD. The last approval closes the incident. | meeting notes | `REVIEW_CHAIN` |
| A2 | MIMT can create an incident by hand, for an email that never arrives. | this plan | `WHO["create"]` |
| A3 | Only MIMT corrects or fills in an incident's details. | meeting notes | `WHO["edit"]` |
| A4 | MIMT accepts or dismisses a change brought by a later email. | open question 1 | `WHO["accept"]`, `WHO["dismiss"]`, `MUST_HOLD` |
| A5 | MIMT chooses whether to run the assessment again. It is never automatic. | Hitesh, Dec 3 | `WHO["reassess"]`. Automatic re-run: code, one line in `accept` and `edit` |
| A6 | Only the reviewer holding the incident approves, edits the draft or overrides. | meeting notes | `WHO`, `MUST_HOLD` |
| A7 | Only 1LOD asks for a re-draft. Only 2LOD sends back. | old workflow document | `WHO["redraft"]`, `WHO["return"]` |
| A8 | Either reviewer can reject at any time, holding the incident or not. A rejection by 1LOD still goes to 2LOD. | meeting notes | `WHO["reject"]` |
| A9 | Only reviewers comment. Comments work at every stage, also after closing, and approval does not need them resolved. | old workflow document | `WHO` comment rows |
| A10 | No approval while a change from an email is waiting. | this plan | `PENDING_BLOCKS_APPROVAL` |
| A11 | An incident has Sparsha's 19 fields of Nov 9: the number plus 18. Eleven of the 18 are must fields. | Sparsha, Nov 9 | `FIELDS` |
| A12 | Four more fields exist because the notification template or the drafting agent uses them: management actions, PIR, executive lead name and contact. | old code | `EXTRA_FIELDS` |
| A13 | The labels each field has in the ServiceNow email. Guesses until real emails arrive. | none yet | `LABELS` |
| A14 | A known location that is not United States or Global is not reportable, with no AI call. A missing location goes to the AI. | old workflow document | `LOCATION_RULE`, `REPORTABLE_LOCATION`, `UNKNOWN_LOCATIONS` |
| A15 | A P1 is always reportable. The AI still assesses it, and a "no" from the AI becomes a red flag for 1LOD. | meeting notes | `P1_ALWAYS_REPORTABLE`, `P1` |
| A16 | The drafting agent drafts every incident, reportable or not. | Satish, Dec 4 | `DRAFT_EVERY_INCIDENT` |
| A17 | Reportable means Q1 is met and at least one of Q2, Q3, Q4 is met. | old workflow document | `reportable()` |
| A18 | An empty must field is shown as missing and blocks nothing. Once ServiceNow says Resolved, every field is a must. | Sparsha's list; email intake cannot reject | `missing()` |
| A19 | A later email is held until a person rules on it. It is not applied first. | this plan | code: about 5 lines in `workflow.emailed` |
| A20 | A change is accepted or dismissed as a whole, not field by field. | this plan | code: a few lines in `accept` |
| A21 | An email for a closed incident is logged and changes nothing. | this plan | code: see open question 4 |
| A22 | The workflow ends when the last reviewer approves. Nothing is sent to a regulator. | open question 2 | code: see open question 2 |
| A23 | The codes of the impacted applications are added by a person through the LeanIX lookup. | this plan | code: a line in `policy.LABELS` if the email carries them |
| A24 | Exports (Excel, Word) are built in the UI from the month's data. | this plan | code: one file of about 35 lines for server CSV |
| A25 | Nothing is migrated from the old system. | this plan | a one-off script per old table |

A16 differs from the meeting notes and the old code, where a not-reportable incident was not drafted. It is built as Satish stated it and is one line to reverse.

### Needed from RBC before the email part can be finished

- Three real ServiceNow emails: one for a new incident, one update, one resolution. `policy.LABELS` is a guess until then.
- How the app may read the mailbox: Microsoft Graph, IMAP or something else, and with which credentials.
- Whether every email carries the whole incident or only what changed. The design handles both.

---

## 2. Workflow

`status` names who holds the incident: an agent (`assessing` is the assessment agent, `drafting` the drafting agent) or a reviewer (`lod1`, `lod2`). `closed` means the last reviewer approved: with `reportable = true` it is handed to Reg Relations, with `false` it is filed as not reportable. Everyone can read everything, including a change waiting in `pending`.

```
first email ─▶ assessing ─▶ drafting ─▶ lod1 ──approve──▶ lod2 ──approve──▶ closed
                 ▲                       ▲ │                │
                 │                       │ └◀────return─────┘
                 └── reassess, from lod1 or lod2
```

Who may do each action is `policy.WHO`; the "Who" column shows today's assumption. The condition and effect are `workflow.decide`.

| Action | Who (assumption) | Condition | Effect |
|---|---|---|---|
| first email | servicenow | the email names an incident number | incident starts in `assessing` with the fields the email carried |
| later email | servicenow | it changed a field since the previous email | the changed fields wait in `pending`; `details` is not touched. On a closed incident it is only logged. |
| `accept` | mimt (A4) | a change is waiting, not closed | `pending` is merged into `details`; nothing is re-assessed |
| `dismiss` | mimt (A4) | a change is waiting | `pending` is emptied. The same change is not offered again unless ServiceNow changes that field again. |
| `edit` | mimt (A3) | not closed | merges fields into `details`; nothing is re-assessed |
| `reassess` | mimt (A5) | status is `lod1` or `lod2` | → `assessing`, then drafting and every reviewer again |
| create by hand | mimt (A2) | number not already used | same as a first email |
| `edit_draft` | the reviewer holding it (A6) | a draft exists; values are text | merges fields into `draft`; no agent run |
| `approve` | the reviewer holding it (A6) | no change waiting (A10) | → the next reviewer; from the last reviewer → `closed` |
| `return` | lod2, holding it (A7) | reportable | → `lod1`; 2LOD explains with comments |
| `redraft` | lod1, holding it (A7) | reportable, at least one open comment | → `drafting` → back to `lod1` |
| `override` | the reviewer holding it (A6) | not reportable, note required | `reportable = true` → `lod1`. If it was rejected before a draft existed → `drafting` |
| `reject` | either reviewer, holding it or not (A8) | not closed, note required | `reportable = false`. By 1LOD it waits for 2LOD. By 2LOD it closes. |
| `retry` | anyone | an agent step failed | clears `error`; a worker runs the step again |
| `comment` | a reviewer (A9) | 1 to 5,000 characters | appends a comment, optionally anchored to highlighted text |
| `edit_comment`, `delete_comment` | the comment's author role | comment is open | |
| `resolve`, `reopen` | a reviewer (A9) | comment is open, or resolved | comments never auto-resolve |

A note is at most 5,000 characters.

Agent steps (role `agent`):

- **assessing**
  1. Location known and not United States or Global → not reportable. No model call (A14).
  2. P1 → reportable by rule. One model call still answers the four FRB questions. If they would make it not reportable, `assessment` also holds a `rule` entry, which the UI shows to 1LOD as a red flag (A15).
  3. Otherwise one model call answers the four FRB questions. `reportable = Q1 and (Q2 or Q3 or Q4)` (A17).
  4. Every result goes to `drafting`, reportable or not (A16).
- **drafting**: one model call writes the 6 prose fields. It receives the incident, the assessment, the current draft with human edits, and every open comment from both LODs. First draft, re-draft and the draft after a re-run are the same call. The 7 factual fields are copied from the incident on every draft, and a fact the incident does not have reads "TBC". Always lands on `lod1`.

A missing location counts as unknown, so it goes to the model.

**How an email is read** (`intake.parse`, no model):

1. The incident number is the first `INC` followed by digits in the subject or body. An email with none is ignored and logged.
2. Each line of the form `Label: value` whose label is in `policy.LABELS` fills one field. A value runs on over the following lines until a blank line or the next label-shaped line.
3. Labels we do not know are skipped.

**How a change is worked out** (`workflow.emailed`, pure): the email's fields are compared with what ServiceNow sent last time, not with `details`. Only what ServiceNow changed is offered. A change that already matches `details` is dropped. So a delivered-twice email changes nothing, a dismissed change does not come back, and a correction made by hand is never challenged by an email that did not touch that field.

**An agent result is applied only if nothing has changed the incident since the worker claimed it.** A comment, an edit, an email change or a rejection during the model call releases the worker's lease. Its result is then dropped, and if the step is still due, a worker runs it again on the current row. So a draft never ignores a comment that arrived while it was being written, and a result from an earlier run can never overwrite later work.

Business rules live in `policy.py` (the assumptions), `workflow.decide` and `workflow.emailed`, `agents.assess` and `agents.draft`, and `intake.parse`. Nowhere else.

---

## 3. Data model

Three tables. The DDL in the appendix documents each column.

- **`incidents`**: one row per incident, the current state. `details` is what the system believes, and after creation only a person's action changes it, never an email. `servicenow` is what ServiceNow last emailed. `pending` is the difference nobody has ruled on yet, so the UI shows `details[field]` beside `pending[field]`. These, with `assessment`, `draft` and `comments`, are JSON because they are always read and written whole, never queried by field, and the form's field list changes more often than the workflow does.
- **`events`**: only ever inserted into. Every change writes one row holding the columns it set, plus the note. This one table is the audit trail, the UI activity log, the draft history behind Diff, and the source of the closing time. An agent's event also names the model and the prompt version that produced it.
- **`apps`**: the CUSO application catalogue (about 2,600 rows), read-only. It holds what the assessment reads about an application: criticality, data classification, SOX and payment flags. Load once:

```sql
INSERT INTO apps SELECT app_code, app_name, data || jsonb_build_object('description', app_description)
FROM anchor_ai_dev.cuso_applications;
```

`apps` and LeanIX are two sources with two jobs. LeanIX is called live by the edit form to turn a typed code into a name and description. `apps` gives the assessment the CUSO attributes. Likewise `impacted_applications` is MIMT's wording for the notification, and `app_codes` are the keys into `apps`.

**Two field lists, not to be confused.** An incident has 19 fields: the number plus the 18 in `policy.FIELDS`, from Sparsha's list of Nov 9, and 4 extras in `policy.EXTRA_FIELDS`. The notification template, which is the `draft` column, has 13 fields: 6 written by the drafting agent (`models.Prose`) and 7 facts copied from the incident (`agents.draft`). The 13 come from the old workflow document and the old drafting code.

Regulatory Requirements (15 static rows, always sent in full) move into `prompts/assessment.md`. They are prompt text, not data.

---

## 4. Files

```
main.py                         replaced: two lines that start uvicorn on backend.api:app
ocp/                            exists; check it first (section 13, step 0)
backend/
  schema.sql            34      3 tables and 3 indexes, applied at startup
  policy.py             62      every business assumption: who may do what, the fields, the rules' switches
  models.py             39      the shapes that enter the system: the incident's fields, the request, the model's answers
  workflow.py           93      decide(): every human action. emailed(): what a later email does. Both pure
  intake.py             57      parse() an email, ingest() it, and the loop that reads the mailbox
  mailbox.py           ~25      unread() and mark_read(), written once the mailbox type is known (section 9)
  db.py                 48      pool, query(), create(), change()
  llm.py                24      ask(prompt, inputs, schema)
  agents.py             76      assess(), draft(), and the worker loop that claims and runs them
  api.py                82      5 routes, no logic
  leanix.py            ~35      application lookup, ported from the old service (section 9)
  evaluate.py           31      scores a model and prompt against cases with known answers (section 6)
  prompts/assessment.md         system prompt: FRB criteria + regulatory requirements
  prompts/drafting.md           system prompt: style guide
evaluation/cases.jsonl          incidents with the right answer, exported from the old evaluation data
tests/
  test_workflow.py              43 cases for decide(), emailed() and policy; needs nothing
  test_end_to_end.py            9 tests through the API and workers; needs a scratch Postgres
```

Dependencies: `fastapi`, `uvicorn`, `psycopg[binary,pool]`, `openai` (which brings `httpx` and `pydantic`). Dev: `pytest`. Pin the versions in the requirements file at the first build, because `llm.py` uses a `beta` endpoint of the SDK.

Environment: `DATABASE_URL`, `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL`, plus the mailbox and LeanIX variables. Each is read in the one module that uses it. `WORKERS` (default 2) and `INTAKE` (default 1) say which jobs a deployment runs. Put the schema in the DSN (`?options=-csearch_path%3Danchor`). Nothing loads a `.env` file: OCP injects the variables, and locally they are exported in the shell.

Five ideas carry the design:

1. **One way to change an incident's data.** `db.change()` locks the row, asks a function what to set, updates, and logs the event, in one transaction. A change cannot skip the audit log, and two users cannot overwrite each other. Two statements sit outside it on purpose: `CREATE` in `db.py` inserts the row and its event together, and `CLAIM` in `agents.py` sets only the lease.
2. **One place for rules.** `workflow.decide()` and `workflow.emailed()` are pure, so they are tested without a database, a mailbox or a model.
3. **Emails propose, a person decides.** An email only ever creates an incident or fills `pending`. After creation, `details` changes only through a person's action.
4. **Status is the queue.** An incident whose status is `assessing` or `drafting` is work. Workers claim it from Postgres with a lease. Retry, crash recovery, dropping a stale result and the normal path are the same code. There are no DB triggers, no LISTEN/NOTIFY, no job table.

5. **Assumptions are data.** Who may do what, the review chain, the incident's fields and the switches on each rule are lines in `policy.py`, each tagged with its row in section 1. `decide` holds the conditions and effects; it never names a role.

**One service, with seams.** The backend is one small deployable with its own database, which is what a microservice is. Its parts meet at one function each, so any part can be replaced or deployed on its own without touching the others:

| Part | The only thing the rest sees | Replace it when |
|---|---|---|
| mailbox | `unread()`, `mark_read(id)` | the mailbox type changes, or ServiceNow REST replaces email |
| intake | `ingest(subject, body)` | the email format changes |
| rules | `decide(inc, role, action, body)`, `emailed(inc, fields)`, `policy` | the business answers a question |
| storage | `create()`, `change()`, `query()` | never, short of leaving Postgres |
| model gateway | `ask(prompt, inputs, schema)` | the gateway or SDK changes |
| agents | `STEPS`, `work()` | a step is added, such as sending |
| LeanIX | `lookup(code)` | the catalogue API changes |
| API | 5 routes | the UI needs something new |

The same image runs as up to three deployments: API only (`WORKERS=0 INTAKE=0`), agent workers (`WORKERS=n INTAKE=0`), mailbox reader (`WORKERS=0 INTAKE=1`). By default one deployment does all three. It is not split into several services with their own databases and network calls: at tens of incidents a month that would add deployments, failure modes and code, and make a changed assumption harder to apply, not easier.

**Why there are no `routers/`, `services/`, `agents/` or `prompt_iterations/` folders.** The old backend had them, with 47 files across four layers, and a change meant following one request through all of them. Here each file is one job and is named for it, so the file list is the map. A folder holding a single file would add a click and no information. Split a file into a folder when it passes about 300 lines or a second team owns part of it.

| Old | New |
|---|---|
| `routers/` (several files) | `api.py` |
| `services/` (workflow, assessment, drafting, intake) | `workflow.py`, `agents.py`, `intake.py` |
| `agents/`, `tools/` | `agents.py`, `llm.py`, `db.py` |
| `evaluation/prompt_iterations/` and `prompt_config.py` | `prompts/*.md`, with git history as the versions |
| `evaluation/` scripts | `evaluate.py` |
| `config.py`, constants spread over files | `policy.py`, environment variables |

**Where to change what**

| To change | Go to |
|---|---|
| who may do an action, the review chain, a rule switch | `policy.py` |
| the incident's fields, or the label a field has in the email | `policy.FIELDS`, `policy.LABELS` |
| what an action requires or does | its `case` in `workflow.decide` |
| the model | the `LLM_MODEL` environment variable |
| what the AI is told | `prompts/assessment.md`, `prompts/drafting.md`, and the field descriptions on `models.Prose` |
| how reportability is decided | `policy.reportable`, `agents.assess` |
| what goes into the draft's facts | `agents.draft` |
| how an email is read | `intake.parse` |
| how the mailbox, the gateway or LeanIX is reached | `mailbox.py`, `llm.py`, `leanix.py` |
| a new agent step, such as sending | a function and an entry in `agents.STEPS` |
| a route | `api.py` |

Where each shape lives: the incident's field list is in `policy.py`; the create request and the model's answers are in `models.py`. A comment is built in one place, `decide`. A draft is the six `Prose` fields plus the seven facts built in `agents.draft`.

---

## 5. API

The role comes from an `X-Role` header (`mimt`, `lod1`, `lod2`). There is no auth yet; see section 12.

| Route | Does |
|---|---|
| `POST /api/incidents` | creates `{number, details}` by hand, the fallback for a missing email (mimt, A2). Returns the row in `assessing`. |
| `GET /api/incidents` | every open incident, full rows. Feeds the queues; a non-empty `pending` is a change waiting. |
| `GET /api/incidents?closed=YYYY-MM` | incidents closed in that month, with `closed_at`. Feeds the dashboard, the archive and the exports. |
| `GET /api/incidents/{number}` | the full row, a light activity log (`at`, `role`, `action`, `note`, `status`), and `previous_draft` |
| `POST /api/incidents/{number}/{action}` | every action in section 2. Body, when the action needs one: `{note}`, `{text, anchor}`, `{id}`, `{id, text}`, or the fields to edit. Returns the updated row. |
| `GET /api/apps/{code}` | LeanIX lookup for the edit form; 404 if no match |

Every incident in a response also carries `missing`, the must fields still empty (A18). There is no route for email: the backend reads the mailbox itself.

Errors: 403 not allowed in this state, 404 unknown incident, 409 duplicate number, 422 invalid input. Anything else is a 500, which means a bug.

Only the create request is typed in OpenAPI. The action body is a plain object that `decide` validates, and responses are rows as stored.

**What the UI has to change.** This is the largest piece of work left, and this plan does not design it.

- Call one action route in place of the 16 review and comment routes, with the new status names.
- Replace the intake form with an edit form on an existing incident (`edit` for details, `edit_draft` for the draft). Empty fields are the ones the email did not carry, and `missing` lists the must fields among them. `app_codes` come from the LeanIX lookup.
- **Updates:** when `pending` is not empty, show every role each field's current value beside the new one. Accept and Dismiss appear for the roles `policy.WHO` allows, which is MIMT by assumption A4. Tell the reviewers why Approve is unavailable.
- **Re-run:** after an edit or an accepted change, offer "Run the assessment again" (`reassess`).
- **Polling:** while status is `assessing` or `drafting`, re-fetch the incident every few seconds. If `error` is set, show it with a Retry button.
- **Diff:** `draft` against `previous_draft`, the version before the last change.
- **Dashboard and exports:** from `?closed=YYYY-MM`. Time taken is `closed_at - created_at`. The FRB sheet is the rows with `reportable = true`. Per-stage times come from an incident's activity log. The UI builds the Excel and Word files (A24).

---

## 6. Agents and prompts

- Code holds no prose and prompts hold no code. The user message is the inputs as JSON. The instructions are the `.md` system prompt plus the field descriptions on the Pydantic output model.
- `Assessment` returns `met: bool` per criterion. The old "does the text start with yes" check is gone. The decision tree is applied in code; the model never sets the flag. `confidence` is stored and shown to the reviewer; no code branches on it.
- `template_schema.json` is replaced by the `Prose` field descriptions.
- **Each agent event records the model name and the prompt's git blob id.** `git log --find-object=<id>` finds the commit that wrote that prompt, so a decision can be traced to the exact prompt text.

**Carry the tuned prompts over.** They are the one asset worth keeping, and they are not in this document. The live versions are assessment v11 and drafting v4. Copy the real text from the old repo's history, then:

- `assessment.md`: keep role and mindset, Q1 to Q4 with their thresholds, the containment check, the deadline/channel override, confidence calibration and the four reference examples. Drop the "begin with Yes or No" format, the MIMT-draft, reviewer-feedback and similar-incident context notes. Paste in the 15 regulatory requirement rows. Say that `applications` is catalogue context and that a criticality label alone is never evidence.
- `drafting.md`: keep the style guide, field rules, early-stage sentences and self-check. Drop the workflow narrative and the baseline and stage text. Add the redraft rule: when `comments_to_address` is not empty, change only what the comments ask for and return every other field and sentence verbatim. When `current_draft` is present and there are no comments, the incident was re-assessed: bring the draft in line with the incident's details and keep human wording that is still true. Say that a field may be missing and must then be written as "TBC", never invented. Say that the incident may have been assessed as not reportable and is drafted all the same, in case a reviewer overrides.

**Prompts are plain files, read at every call.** The old backend had a `prompt_iterations/` folder with one file per version and a config naming the active one. Here the active prompt is the file, and its versions are its git history, so there is never a second copy to keep in step. Every agent event records the model and the prompt id that produced it.

**When the model is deprecated, or a prompt is changed** (`backend/evaluate.py`):

1. `evaluation/cases.jsonl` holds incidents whose right answer is known, one per line: `{"number", "details", "reportable"}`. Seed it from the old evaluation data, where a human assessment exists for each incident. Add closed incidents over time: `SELECT number, details, reportable FROM incidents WHERE status = 'closed'`.
2. Run `LLM_MODEL=<current model> python -m backend.evaluate evaluation/cases.jsonl`. It prints how many cases were assessed right and each one that was not, and writes every answer and draft to `cases.<model>.jsonl`.
3. Run it again with the new model, or on a branch with the edited prompt. Compare the two scores and the two answer files. Drafts have no automatic score: read the two versions side by side.
4. If the new score is not worse and the drafts read as well, change `LLM_MODEL` in the deployment, or merge the prompt. Nothing else changes.

Prompts and model answers are not written to the log. When a step fails, the error message is stored on the incident and shown; if the model refused, its refusal text is part of that message.

---

## 7. Scaling and operations

Volume is tens of incidents a month. The lease is there for correctness: crash recovery, retry and dropping stale results. Running any number of workers and replicas safely comes with it at no extra code.

| Concern | How it is handled |
|---|---|
| More API traffic | The API holds no state. Add replicas behind the OCP route. |
| More agent work | Each replica starts `WORKERS` worker threads, 2 by default. A worker claims one incident with `FOR UPDATE SKIP LOCKED` and a 10-minute lease, so no two workers take the same step. Add replicas or raise the thread count. |
| A worker or pod dies mid-step | The lease expires and another worker takes the incident. Nothing is lost and nothing needs a restart. A deploy during a model call therefore delays that incident by up to 10 minutes. |
| People acting while an agent works | The model call holds no lock or connection. The action goes through and releases the lease (section 2). |
| Reading the mailbox | Every replica tries every 30 seconds. A Postgres advisory lock lets one in at a time, so emails are applied in order. An email is marked read only after it is applied; if the pod dies in between, the repeat changes nothing. |
| A step fails | The incident keeps its status with `error` set, and waits for someone to click Retry. Nothing alerts; see section 12. |
| Growing history | The open list reads a partial index over open incidents only. Closed incidents are read one month at a time through an index on the closing event. |
| Replicas starting together | `schema.sql` takes an advisory lock, so they apply it one at a time. |
| A new field from ServiceNow | one entry in `policy.FIELDS` and one in `policy.LABELS` |
| A new human action | one `case` in `decide`, one row in `policy.WHO` and one test line |
| A new review stage | an entry in `policy.REVIEW_CHAIN` and `ROLES`, its rows in `WHO`, and the status in the `CHECK` constraint |
| A new agent step | one function, one entry in `STEPS`, and the status in the `CHECK` constraint |

Measured on revision 2 with 200,000 closed incidents and 400,000 events: open list, work claim and incident detail each under 0.1 ms. The queries and indexes have not changed since.

---

## 8. Why not X

The questions a reviewer will ask, each with the reason for the choice made.

| Why not... | Because |
|---|---|
| a model to read the email | The email is a template, so fixed rules read it exactly and repeatably. A model could misread a priority, and nobody could say why. |
| applying an email update straight away | It would overwrite a field corrected by hand, and the reviewers would be reading facts nobody had checked. A19 covers the switch. |
| the ServiceNow REST API or a webhook | Email is the access RBC is providing. If REST arrives later, it replaces `mailbox.py` and `intake.parse`; `ingest` and everything after it stay. |
| a table of emails | What the workflow needs from an email is kept: `servicenow` holds its fields and `events` logs each update. The mailbox keeps the original. |
| a job-queue library (Procrastinate, PGQueuer, Celery) | A job table would repeat what `status` already says, and the two could disagree. The claim is five lines of SQL on the row that already exists. |
| LISTEN/NOTIFY in place of a 2-second poll | The old system had it. It needs a dedicated connection per worker and still needs a poll for notifications missed during a restart. Two seconds is invisible next to a model call. |
| a state-machine library | Every rule also depends on the role and on data (a note, an open comment, an existing draft). The library would hold the arrows and `decide` would still hold the rules. |
| an ORM | There are ten SQL statements. |
| a migration tool (Alembic) now | There is no production data to migrate. Section 12 says when to add it. |
| a `closed_at` column | The closing event already has the time and cannot drift from the audit trail. A column would be set in two rules and would put a clock into a pure function. |
| a `comments` table | No query ever asks for comments on their own. They load with the incident, and their history is in `events`. |
| a typed body per action | Fifteen actions share one route. A union of body models would be more code than the checks in `decide`, which the unit tests cover. |
| several microservices | See "One service, with seams" in section 4. The parts are already separable; the workers and the mailbox reader can run as their own deployments by setting `WORKERS` and `INTAKE`. |
| a `prompt_iterations/` folder with a version switch | Two copies of a prompt drift apart, and the switch is one more thing to get wrong. Git already keeps every version, and each agent event names the one that was used. |
| a config file or database table for the policy | `policy.py` is the config: it is typed, reviewed in a pull request and covered by the tests. A table would let a rule change with no test run. |
| websockets or server-sent events for the UI | Polling one incident every few seconds while an agent works is a few requests per incident. |
| LangChain or an agent framework | Each step is one structured call with fixed inputs. There is no tool use and no loop. |
| a database trigger or grant to make `events` append-only | A grant is the right tool and needs a second database role, which is an OCP setup decision. Until then no statement in the code updates or deletes an event. See section 12. |
| a larger connection pool | A connection is held for one short transaction, never during a model call. The default of 4 serves the two workers, the mailbox reader and the API. |

---

## 9. Mailbox and LeanIX

**Mailbox.** `mailbox.py` is the only code that knows how the mailbox is reached. Two functions, about 25 lines, written once RBC says how the app may read it:

- `unread() -> list[(id, subject, body)]`: the unread emails in the inbox, **oldest first**, body as plain text.
- `mark_read(id)`.

With Microsoft Graph that is a client-credentials token, `GET /users/{mailbox}/mailFolders/inbox/messages` filtered on `isRead eq false` and ordered by `receivedDateTime`, with the header `Prefer: outlook.body-content-type="text"`, and a `PATCH` that sets `isRead`. `httpx` is already installed. With IMAP it is the standard library's `imaplib`.

Everything after `unread()` is written and tested: `intake.collect` reads the mailbox once, `intake.ingest` applies one email, `intake.parse` reads it.

**LeanIX.**

`leanix.lookup(code) -> dict | None`, called by `GET /api/apps/{code}`. Returns the app code, name, display name and description, or `None` when there is no match.

Port it from the old LeanIX service rather than rewriting it, because the GraphQL query and the second token header must match what the gateway expects:

1. PingFederate token: client-credentials grant with the Apigee client id and secret.
2. LeanIX token: client-credentials grant against the LeanIX auth URL, client id `apitoken`, the LeanIX API token as the secret, sent with the PingFederate bearer token.
3. One GraphQL query for the Application fact sheet whose external id is the upper-cased app code. Both tokens go in the request headers.

Keep: the 10-second timeout, the CA bundle, and the 403 message that says the Apigee app must be subscribed to both LeanIX APIs. Drop: the token cache, its lock and the 401 refresh-and-retry. Fetch both tokens on each lookup and mark it `# shortcut: three HTTP calls per lookup; cache the tokens if lookups become frequent`. The edit form calls this once per application typed.

---

## 10. Rules for the coding agent

Save this section as `AGENTS.md` in the repo root.

1. A business assumption is a line in `policy.py`, tagged with its id from section 1, and never a literal in another file. `decide` never names a role. The condition and effect of what a person may do goes in `workflow.decide`. A rule about what an email does goes in `workflow.emailed`, and how an email is read goes in `intake.parse`. A rule about reportability or the draft goes in `agents.assess` or `agents.draft`. Nowhere else.
2. An incident's data is modified only through `db.change`. `CREATE` and `CLAIM` are the only other statements that write to `incidents`. After creation an email never writes to `details`, and no model call ever reads an email.
3. `events` is only ever inserted into.
4. A shape that enters the system is defined once: the incident's field list in `policy.py`, the rest in `models.py`.
5. Every `Details` field is optional, so code that reads one handles `None`. A field added after go-live is read with `.get()`, because older rows do not have it.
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

- Incidents are created from ServiceNow emails, not typed into a form. No field is mandatory.
- Later emails become changes that a person accepts or dismisses.
- The assessment can be run again on request.
- Not-reportable incidents are drafted too (A16).
- A P1 is assessed by the AI and flagged when the AI disagrees (A15).
- Must fields that are empty are shown, not refused (A18).
- A failed redraft stays in `drafting` with the error shown and a Retry button. The old code returned it to 1LOD silently.
- Anyone can retry. The old code allowed only 1LOD.
- A deleted comment is removed. Its text survives in the event that created it.
- The date of occurrence is the `YYYY-MM-DD` date found in the impact start time, or "TBC".
- An action taken while an agent is working restarts that agent step.
- A redraft copies the seven factual fields from the incident again.
- A stored prompt-version number is replaced by the model name and prompt id on each agent event.

---

## 12. Known limits

- **The email labels are guesses.** `policy.LABELS` was written without a real ServiceNow email. Until it is checked against real ones, expect empty fields.
- **The parser reads plain `Label: value` lines.** A line inside a description that itself looks like a label, such as "Note: ...", ends that description. An HTML table layout needs `mailbox.unread` to return text, or a different `parse`.
- **An email that cannot be applied stops intake.** If one email keeps failing for a reason other than "no incident number", it stays unread and the emails behind it wait, so that order is kept. The log shows it every 30 seconds. Alert on it.
- **Whoever rules on email changes is in the critical path.** A change nobody accepts or dismisses blocks approval (A10).
- **Up to 30 seconds** pass between an email arriving and the incident appearing.
- **An incident assessed on a thin first email** may be assessed wrongly. The LODs see the same thin details, and the details can be filled in and the assessment re-run.
- **No auth.** Anyone can send any `X-Role`. Acceptable for the POC only. SSO must replace the header before real users or real incident data. Until then an event records a role, not a person, and "the comment's author" means anyone with that role.
- **`events` is append-only by convention.** To enforce it, run the app under a database role that has only `INSERT` and `SELECT` on `events`, and apply the schema under the owner. That needs two roles set up in OCP.
- **Evaluation is a small script, and it needs cases.** The automated tests fake the model, so they prove the plumbing, not the answers. `evaluate.py` measures the answers, but only once `evaluation/cases.jsonl` is filled from the old evaluation data. Cases added from closed incidents are biased, because the reviewers saw the model's answer first. Drafts are compared by reading; there is no automatic draft score. Before go-live, run the old evaluation incidents through it and compare with the old results.
- **The location rule skips the model**, so it leaves no model answer to compare with.
- **A redraft returns all six prose fields.** A human's edits survive only as far as the model follows the "verbatim" instruction. The Diff against `previous_draft` shows every change, and 1LOD must read it before approving.
- **The location rule matches words** (A14). A city alone, such as "New York", reads as not US.
- **A drafted not-reportable incident costs one model call** that is wasted if nobody overrides (A16).
- **Policy covers who, which fields and the rule switches.** A wholly new step or action is still code; section 1 gives each cost.
- **An edit or accepted change after the first draft** reaches the notification only at the next redraft or re-run. Until then a LOD can edit the fact in the draft directly.
- **A failed step waits for a person.** Nothing alerts on `error`. Add an alert on `SELECT count(*) FROM incidents WHERE error IS NOT NULL` when the system has an on-call owner.
- **An action or an email update during a step costs one extra model call**, because the step runs again.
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

0. **Before any code, remove the three unknowns.**
   - Get three real ServiceNow emails and the way to read the mailbox (section 1). Fix `policy.LABELS` against them and add each as a test case.
   - From an OCP pod, make one structured-output call to the gateway with a two-field schema. That proves TLS, the proxy and JSON-schema `response_format` in one go. If the gateway rejects the schema, `llm.ask` asks for a JSON object and validates it with `schema.model_validate_json`; nothing outside `llm.py` changes.
   - Read `ocp/`: the start command, port, environment variable names and probe paths. Match them. Add a health route only if a probe needs one.
1. `schema.sql`, `db.py`. Create a scratch database named `anchor_test`. Load `apps` into the dev database.
2. `policy.py`, `models.py`, `workflow.py`, `tests/test_workflow.py`. Green.
3. `llm.py`, and the prompts carried over (section 6).
4. `agents.py`, `intake.py`, `api.py`, `evaluate.py`, stubs for `mailbox.py` and `leanix.py`, root `main.py`. `tests/test_end_to_end.py` green against `anchor_test`, never the dev database.
5. `mailbox.py` written, `leanix.py` ported. Send one real email end to end. Fill `evaluation/cases.jsonl` from the old evaluation data and record the first score.
6. The UI changes (section 5).

---

## Appendix: reference implementation

#### `backend/schema.sql`
```sql
SELECT pg_advisory_xact_lock(2026);  -- replicas that start together apply the schema one at a time; the key is arbitrary

CREATE TABLE IF NOT EXISTS incidents (
  number     text PRIMARY KEY,                   -- ServiceNow INC number
  status     text NOT NULL DEFAULT 'assessing' CHECK (status IN ('assessing', 'drafting', 'lod1', 'lod2', 'closed')),
  reportable boolean,                            -- current decision; NULL until assessed
  details    jsonb NOT NULL,                     -- the incident's fields (policy.FIELDS); after creation only a person changes it
  servicenow jsonb NOT NULL DEFAULT '{}',        -- the fields as ServiceNow last emailed them
  pending    jsonb NOT NULL DEFAULT '{}',        -- what later emails changed, waiting for a person to accept or dismiss
  assessment jsonb,                              -- models.Assessment, or {"rule": "..."} when a rule decided
  draft      jsonb,                              -- the notification template: 6 prose fields and 7 facts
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
  role   text NOT NULL,                          -- mimt | lod1 | lod2 | agent | servicenow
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

#### `backend/policy.py`
```python
"""Every business assumption, in one place. When the business answers a question, change the line here and run the tests.
The id on each line (A1, A2, ...) is its row in the assumption register, section 1 of the architecture plan."""
import re

ROLES = ("mimt", "lod1", "lod2")  # shortcut: the UI picks the role, no auth; replace with SSO identity before real users
REVIEW_CHAIN = ("lod1", "lod2")   # A1: who reviews, in order. The last approval closes the incident
REVIEWERS = set(REVIEW_CHAIN)

# Who may do what. An action in MUST_HOLD also needs the role to be the one holding the incident (role == status).
WHO = {
    "create": {"mimt"},                                                    # A2: create by hand when no email arrives
    "edit": {"mimt"},                                                      # A3: correct or fill in the incident's details
    "accept": {"mimt"}, "dismiss": {"mimt"},                               # A4: rule on a change a later email brought
    "reassess": {"mimt"},                                                  # A5: run the assessment again
    "approve": REVIEWERS, "edit_draft": REVIEWERS, "override": REVIEWERS,  # A6: only the reviewer holding the incident
    "redraft": {"lod1"}, "return": {"lod2"},                               # A7
    "reject": REVIEWERS,                                                   # A8: either reviewer, holding it or not
    "retry": set(ROLES),
    **dict.fromkeys(("comment", "edit_comment", "delete_comment", "resolve", "reopen"), REVIEWERS),  # A9
}
MUST_HOLD = {"approve", "edit_draft", "override", "redraft", "return"}
PENDING_BLOCKS_APPROVAL = True  # A10: no approval while a change from an email is waiting

# A11: the incident's fields, from Sparsha's list of 2026-11-09. With the incident number they make 19. True marks a must field.
FIELDS = {
    "incident_title": True, "incident_type": True, "priority": True, "change_in_priority_and_details": False,
    "incident_impact_start_time": True, "incident_created_time": False, "impact_duration": False, "incident_closed_time": False,
    "legal_entity": True, "location": True, "impacted_applications": True, "change_related": False,
    "incident_description": True, "incident_status": True, "business_impact": True, "incident_manager": True,
    "resolving_group": False, "root_cause": False,
}
# A12: not on that list, but the notification template or the drafting agent uses them
EXTRA_FIELDS = ("management_actions", "pir", "incident_executive_lead_name", "incident_executive_lead_contact")
# A13: the label each field has in the ServiceNow email. shortcut: guesses; replace with the labels of the real email template
LABELS = {
    "short description": "incident_title", "type": "incident_type", "state": "incident_status", "priority": "priority",
    "legal entity": "legal_entity", "location": "location", "impacted applications": "impacted_applications",
    "description": "incident_description", "business impact": "business_impact", "incident manager": "incident_manager",
    "impact start": "incident_impact_start_time", "priority change": "change_in_priority_and_details",
    "created": "incident_created_time", "impact duration": "impact_duration", "closed": "incident_closed_time",
    "change related": "change_related", "resolving group": "resolving_group", "root cause": "root_cause",
    "management actions": "management_actions", "pir": "pir", "executive lead": "incident_executive_lead_name",
    "executive lead contact": "incident_executive_lead_contact",
}

LOCATION_RULE = True  # A14: a known location outside these is not reportable, with no model call
REPORTABLE_LOCATION = re.compile(r"\b(united states|usa?|global)\b")
UNKNOWN_LOCATIONS = {"", "no data found", "unknown", "n/a", "na", "none", "tbd", "tbc"}
P1_ALWAYS_REPORTABLE = True  # A15: the model still assesses a P1; if it finds no impact the incident is flagged
P1 = re.compile(r"\s*(p|priority\s*)?1(?!\d)", re.I)  # "1 - Critical", "P1" and "Priority 1", but not "10"
DRAFT_EVERY_INCIDENT = True  # A16: the drafting agent runs on not-reportable incidents too


def reportable(met: dict) -> bool:
    """A17: the FRB decision tree over the model's four answers. Q1 is the gate, then any one of Q2 to Q4."""
    return met["data_system_impact"] and (met["operational_impact"] or met["financial_reputational_impact"] or met["systemic_risk"])


def missing(details: dict) -> list[str]:
    """A18: the must fields still empty, shown to the user and blocking nothing. Once ServiceNow says Resolved, every field is a must."""
    resolved = (details.get("incident_status") or "").strip().lower() == "resolved"
    return [f for f, must in FIELDS.items() if (must or resolved) and not details.get(f)]
```

#### `backend/models.py`
```python
"""Every shape that enters the system: the incident's fields, the create request and the model's answers."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, create_model

from backend import policy

Role = Literal[*policy.ROLES]
# All optional and free text, as ServiceNow emails them: an email cannot be sent back as invalid. The field list is policy's.
Details = create_model("Details", __config__=ConfigDict(extra="forbid"), app_codes=(list[str], []),  # app_codes: LeanIX catalogue codes
                       **{f: (str | None, None) for f in (*policy.FIELDS, *policy.EXTRA_FIELDS)})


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
"""Every business rule for changing an incident: what a person may do, and what an email does. Pure: no DB, no LLM."""
from datetime import datetime, timezone
from uuid import uuid4

from backend import policy
from backend.models import Details

NEXT = dict(zip(policy.REVIEW_CHAIN, (*policy.REVIEW_CHAIN[1:], "closed")))  # who gets the incident after an approval
FIRST = policy.REVIEW_CHAIN[0]


def decide(inc: dict, role: str, action: str, body: dict) -> dict:
    """Return the columns this action sets, or raise PermissionError."""
    status, reportable, comments = inc["status"], inc["reportable"], inc["comments"]
    text, note = (str(body.get(k, "")).strip() for k in ("text", "note"))

    def need(ok):
        if not ok:
            raise PermissionError(f"{role} cannot {action} while status is {status}")

    # who may do it is policy; the conditions below are the rest of the rule
    need(role in policy.WHO.get(action, ()) and (action not in policy.MUST_HOLD or role == status))
    need(len(text) <= 5000 and len(note) <= 5000)

    def amend(allowed, patch):
        """Change one comment, or delete it when patch is None."""
        i = next((i for i, c in enumerate(comments) if c["id"] == body.get("id") and allowed(c)), None)
        need(i is not None)
        return {"comments": comments[:i] + ([comments[i] | patch] if patch else []) + comments[i + 1:]}

    def own_open(c):
        return c["role"] == role and not c["resolved"]

    match action:
        case "edit":
            need(status != "closed")
            return {"details": Details.model_validate(inc["details"] | body).model_dump()}
        case "edit_draft":
            need(inc["draft"] is not None and body.keys() <= inc["draft"].keys()
                 and all(isinstance(v, str) for v in body.values()))
            return {"draft": inc["draft"] | body}
        case "accept":  # apply what the ServiceNow emails changed
            need(inc["pending"] and status != "closed")
            return {"details": Details.model_validate(inc["details"] | inc["pending"]).model_dump(), "pending": {}}
        case "dismiss":
            need(inc["pending"])
            return {"pending": {}}
        case "reassess":  # a choice, never automatic; the new result goes past every reviewer again
            need(status in NEXT)
            return {"status": "assessing"}
        case "approve":
            need(not (policy.PENDING_BLOCKS_APPROVAL and inc["pending"]))
            return {"status": NEXT[status]}
        case "reject":  # a rejection waits for the next reviewer; the last reviewer's closes. Allowed while an agent works
            # refused when it would change nothing: already not reportable and already where this rejection would send it
            need(role in NEXT and status != "closed" and note and (reportable is not False or status != NEXT[role]))
            return {"reportable": False, "status": NEXT[role], "error": None}
        case "override":
            need(reportable is False and note)
            return {"reportable": True, "status": FIRST if inc["draft"] else "drafting"}
        case "redraft":
            need(reportable and not all(c["resolved"] for c in comments))
            return {"status": "drafting"}
        case "return":
            need(reportable)
            return {"status": FIRST}
        case "retry":
            need(inc["error"])
            return {"error": None}
        case "comment":
            need(text)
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


def emailed(inc: dict, fields: dict) -> dict:
    """A later ServiceNow email. What it changed since the previous email waits in `pending` for a person; details are not touched."""
    changed = {k: v for k, v in fields.items() if inc["servicenow"].get(k) != v}
    if not changed:
        return {}  # the same email again, or one that changed nothing we read
    waiting = {k: v for k, v in (inc["pending"] | changed).items() if inc["details"].get(k) != v}
    return {"servicenow": inc["servicenow"] | changed, "pending": {} if inc["status"] == "closed" else waiting}
```

#### `backend/intake.py`
```python
"""ServiceNow emails become incidents and updates. No model reads an email: the same email always gives the same result."""
import logging
import re
import time

from backend import db, mailbox, policy
from backend.models import Details
from backend.workflow import emailed

LABEL = re.compile(r"\s*([A-Za-z][A-Za-z /_-]{0,39}):(.*)")  # letters only before the colon, so "07:24" is not a label


def parse(subject: str, body: str) -> tuple[str, dict]:
    """The incident number and every 'Label: value' we know. A value runs on until a blank line or the next label-shaped line."""
    number = re.search(r"\bINC\d{1,47}\b", f"{subject}\n{body}")
    if not number:
        raise ValueError(f"no incident number in: {subject}")
    fields, field = {}, None
    for line in body.splitlines():
        if labelled := LABEL.fullmatch(line):
            field = policy.LABELS.get(labelled[1].strip().lower())  # an unknown label ends the value before it and is skipped
            if field:
                fields[field] = labelled[2]
        elif field and line.strip():
            fields[field] += "\n" + line
        else:
            field = None
    return number[0], {k: v.strip() for k, v in fields.items() if v.strip()}


def ingest(subject: str, body: str):
    """The first email for a number creates the incident, which goes straight to assessment. A later one is an update."""
    number, fields = parse(subject, body)
    if not db.create(number, "servicenow", Details(**fields).model_dump(), fields):
        db.change(number, "servicenow", "email", lambda inc: emailed(inc, fields))


def collect():
    """Read the mailbox once. Every replica tries; the advisory lock lets one in at a time, so emails are applied in order."""
    with db.pool.connection() as c:
        if not c.execute("SELECT pg_try_advisory_xact_lock(2027) AS mine").fetchone()["mine"]:
            return
        for id, subject, body in mailbox.unread():
            try:
                ingest(subject, body)
            except ValueError:
                logging.warning("ignored an email that names no incident: %s", subject)
            mailbox.mark_read(id)  # only after the email is applied, so a crash repeats it and a repeat changes nothing


def poll():
    while True:
        try:
            collect()
        except Exception:
            logging.exception("mailbox")  # the email stays unread and is tried again on the next pass
        time.sleep(30)
```

#### `backend/db.py`
```python
"""Postgres access. change() is the only way an incident's data is modified after it is created."""
import os
from pathlib import Path

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

# the pool's default of 4 connections is enough: each is held for one short transaction, never during a model call.
# The one exception is the mailbox pass, which keeps one while it reads the mailbox.
pool = ConnectionPool(os.environ["DATABASE_URL"], kwargs={"row_factory": dict_row}, open=False)
COLUMNS = ("status", "reportable", "details", "servicenow", "pending", "assessment", "draft", "comments", "error")
CREATE = """
WITH i AS (INSERT INTO incidents (number, details, servicenow) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING RETURNING *),
     e AS (INSERT INTO events (number, role, action, data) SELECT number, %s, 'create', jsonb_build_object('details', details) FROM i)
SELECT * FROM i"""


def init():
    pool.open()
    with pool.connection() as c:
        c.execute(Path(__file__).with_name("schema.sql").read_text())


def query(sql: str, *args) -> list[dict]:
    with pool.connection() as c:
        return c.execute(sql, args).fetchall()


def create(number: str, role: str, details: dict, servicenow: dict) -> dict | None:
    """Insert the incident and its first event together. None if the number already exists."""
    rows = query(CREATE, number, Jsonb(details), Jsonb(servicenow), role)
    return rows[0] if rows else None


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

from backend import db, llm, policy
from backend.models import Assessment, Prose
from backend.workflow import FIRST

CLAIM = """
UPDATE incidents SET claimed_at = now() WHERE number = (
    SELECT number FROM incidents
    WHERE status = ANY(%s) AND error IS NULL AND (claimed_at IS NULL OR claimed_at < now() - interval '10 minutes')
    ORDER BY created_at LIMIT 1 FOR UPDATE SKIP LOCKED)
RETURNING *"""  # the lease outlasts the slowest model call: 3 attempts of 120 seconds


def assessed(assessment: dict, reportable: bool) -> dict:
    return {"assessment": assessment, "reportable": reportable, "status": "drafting" if reportable or policy.DRAFT_EVERY_INCIDENT else FIRST}


def assess(inc: dict) -> dict:
    d = inc["details"]
    location = (d["location"] or "").lower().replace(".", "").strip()  # "U.S." reads as "us"
    if policy.LOCATION_RULE and location not in policy.UNKNOWN_LOCATIONS and not policy.REPORTABLE_LOCATION.search(location):
        return assessed({"rule": "Incident location is not United States or Global"}, False)
    p1 = policy.P1_ALWAYS_REPORTABLE and bool(policy.P1.match(d["priority"] or ""))  # the AI still assesses it, so 1LOD sees what it found
    apps = db.query("SELECT data FROM apps WHERE code = ANY(%s)", d["app_codes"])
    a, by = llm.ask("assessment", {"incident": d, "applications": apps}, Assessment)
    found = policy.reportable({q: answer.met for q, answer in a})
    flag = {"rule": "P1 incidents are always reportable, but the AI found no reportable impact"} if p1 and not found else {}
    return assessed(a.model_dump() | flag, found or p1) | {"note": by}  # the flag is the red mark the UI shows 1LOD


def draft(inc: dict) -> dict:
    d = inc["details"]
    prose, by = llm.ask("drafting", {
        "incident": d, "assessment": inc["assessment"], "current_draft": inc["draft"],
        "comments_to_address": [c for c in inc["comments"] if not c["resolved"]]}, Prose)
    day = re.search(r"\d{4}-\d{2}-\d{2}", d["incident_impact_start_time"] or "")
    facts = {  # copied from the incident on every draft, so a redraft picks up edits to the details. A missing fact reads "TBC"
        "date_of_occurrence": day[0] if day else "TBC",
        "type": d["incident_type"] or "TBC",
        "legal_entity": d["legal_entity"] or "TBC",
        "priority_rating": re.sub(r"^\s*P?(\d+)\s*[-–]\s*", r"P\1 – ", d["priority"] or "TBC", flags=re.I),
        "pir": d["pir"] or "TBC",
        "incident_executive_lead_name": d["incident_executive_lead_name"] or "TBC",
        "incident_executive_lead_contact": d["incident_executive_lead_contact"] or "TBC",
    }
    return {"draft": facts | prose.model_dump(), "status": FIRST, "note": by}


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
import os
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from backend import agents, db, intake, leanix, policy
from backend.models import NewIncident, Role
from backend.workflow import decide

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
    # one image, three jobs. A deployment that should only serve the API sets WORKERS=0 and INTAKE=0
    for _ in range(int(os.environ.get("WORKERS", "2"))):  # agent steps running at once in this replica
        threading.Thread(target=agents.work, daemon=True).start()
    if os.environ.get("INTAKE", "1") == "1":
        threading.Thread(target=intake.poll, daemon=True).start()
    yield
    db.pool.close()


app = FastAPI(lifespan=lifespan)
for exc, code in {PermissionError: 403, ValidationError: 422}.items():
    app.add_exception_handler(exc, lambda _, e, code=code: JSONResponse({"detail": str(e)}, code))


def shown(inc: dict) -> dict:
    return inc | {"missing": policy.missing(inc["details"])}


@app.post("/api/incidents", status_code=201)
def create_incident(new: NewIncident, x_role: Role = Header()):
    if x_role not in policy.WHO["create"]:
        raise PermissionError(f"{x_role} cannot create an incident")
    inc = db.create(new.number, x_role, new.details.model_dump(), {})  # by hand, for when an email never arrives
    if not inc:
        raise HTTPException(409, f"{new.number} already exists")
    return shown(inc)  # status is 'assessing': a worker picks it up


@app.get("/api/incidents")
def list_incidents(closed: str | None = Query(None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$")):
    """Every open incident, or the incidents closed in the given YYYY-MM. Both are bounded, so neither needs paging."""
    rows = db.query(CLOSED_IN, f"{closed}-01", f"{closed}-01") if closed else db.query(
        "SELECT * FROM incidents WHERE status <> 'closed' ORDER BY created_at DESC")
    return [shown(inc) for inc in rows]


@app.get("/api/incidents/{number}")
def get_incident(number: str):
    rows = db.query(DETAIL, number)
    if not rows:
        raise HTTPException(404, f"no incident {number}")
    return shown(rows[0])


@app.post("/api/incidents/{number}/{action}")
def act(number: str, action: str, x_role: Role = Header(), body: dict = {}):
    inc = db.change(number, x_role, action, lambda inc: decide(inc, x_role, action, body), body.get("note"))
    if not inc:
        raise HTTPException(404, f"no incident {number}")
    return shown(inc)


@app.get("/api/apps/{code}")
def get_app(code: str):
    return leanix.lookup(code) or JSONResponse({"detail": f"no application {code}"}, 404)
```

#### `backend/evaluate.py`
```python
"""Measure the agents against cases whose right answer is known. Run it before and after changing the model or a prompt:
    LLM_MODEL=<model> python -m backend.evaluate evaluation/cases.jsonl
Each line of the cases file is {"number", "details", "reportable"}. Incidents in the database are not touched."""
import json
import os
import sys
from pathlib import Path

from backend import agents, db
from backend.models import Details


def run(cases: Path) -> float:
    """Assess and draft every case. Returns the share assessed right, and writes every answer beside the cases file for reading."""
    rows = []
    for case in map(json.loads, cases.read_text().splitlines()):
        inc = {"details": Details(**case["details"]).model_dump(), "draft": None, "comments": []}
        inc |= agents.assess(inc)
        rows.append({"number": case["number"], "expected": case["reportable"], "got": inc["reportable"], "by": inc.get("note"),
                     "assessment": inc["assessment"], "draft": agents.draft(inc)["draft"]})
        if rows[-1]["got"] != rows[-1]["expected"]:
            print(f"{case['number']}: expected reportable={case['reportable']}, got {inc['reportable']}")
    right = sum(r["got"] == r["expected"] for r in rows)
    print(f"{right} of {len(rows)} assessed right with {os.environ['LLM_MODEL']}")
    cases.with_suffix(f".{os.environ['LLM_MODEL']}.jsonl").write_text("\n".join(map(json.dumps, rows)))  # drafts are judged by reading
    return right / len(rows)


if __name__ == "__main__":
    db.init()  # assess reads the application catalogue
    run(Path(sys.argv[1]))
```

#### `tests/test_workflow.py`
```python
import pytest
from backend import policy
from backend.workflow import decide, emailed

D = {"incident_title": "t", "incident_type": "Outage", "incident_status": "Open", "priority": "2 - High", "legal_entity": "CNB",
     "location": "United States", "impacted_applications": "a", "incident_description": "d", "business_impact": "b",
     "incident_manager": "m", "incident_impact_start_time": "2026-11-09 07:24 PT"}
DRAFT = {"title": "t", "impact": "i"}
C1 = {"id": "c1", "role": "lod1", "text": "x", "resolved": False}
def inc(status, reportable=True, **kw):
    return {"status": status, "reportable": reportable, "details": D, "servicenow": {}, "pending": {}, "draft": DRAFT,
            "comments": [], "error": None} | kw

def test_reportable_path():
    assert decide(inc("lod1"), "lod1", "approve", {}) == {"status": "lod2"}
    assert decide(inc("lod2"), "lod2", "approve", {}) == {"status": "closed"}
    assert decide(inc("lod2"), "lod2", "return", {}) == {"status": "lod1"}
    assert decide(inc("lod1", comments=[C1]), "lod1", "redraft", {}) == {"status": "drafting"}
    assert decide(inc("lod1"), "lod1", "edit_draft", {"title": "x"}) == {"draft": {"title": "x", "impact": "i"}}

def test_not_reportable_path():
    nr = inc("lod1", False)
    assert decide(nr, "lod1", "approve", {}) == {"status": "lod2"}                       # 1LOD confirms, 2LOD still has to
    assert decide(nr | {"status": "lod2"}, "lod2", "approve", {}) == {"status": "closed"}
    assert decide(nr, "lod1", "override", {"note": "why"}) == {"reportable": True, "status": "lod1"}   # the draft is already there
    assert decide(nr | {"status": "lod2"}, "lod2", "override", {"note": "why"}) == {"reportable": True, "status": "lod1"}
    assert decide(nr | {"draft": None}, "lod1", "override", {"note": "why"}) == {"reportable": True, "status": "drafting"}  # rejected before a draft existed

def test_reject_from_anywhere():
    gone = {"reportable": False, "error": None}
    assert decide(inc("lod1"), "lod1", "reject", {"note": "why"}) == gone | {"status": "lod2"}     # waits for 2LOD
    assert decide(inc("lod1"), "lod2", "reject", {"note": "why"}) == gone | {"status": "closed"}   # 2LOD is final, even off-turn
    assert decide(inc("assessing", None, draft=None), "lod1", "reject", {"note": "why"}) == gone | {"status": "lod2"}
    assert decide(inc("drafting", error="boom"), "lod2", "reject", {"note": "why"}) == gone | {"status": "closed"}

def test_mimt_updates_details():
    assert decide(inc("lod1"), "mimt", "edit", {"priority": "1 - Critical"})["details"]["priority"] == "1 - Critical"
    with pytest.raises(ValueError):
        decide(inc("lod1"), "mimt", "edit", {"status": "closed"})                           # unknown field
    assert decide(inc("lod2"), "mimt", "reassess", {}) == {"status": "assessing"}           # a choice, never automatic
    assert policy.missing(D) == [] and policy.missing(D | {"priority": None}) == ["priority"]
    assert "root_cause" in policy.missing(D | {"incident_status": "Resolved"})              # Resolved makes every field a must
    assert len(policy.FIELDS) + 1 == 19                                                     # Sparsha's list, with the incident number

def test_an_answer_from_the_business_is_one_line_of_policy(monkeypatch):
    waiting = inc("lod1", pending={"priority": "1"})
    monkeypatch.setitem(policy.WHO, "accept", policy.REVIEWERS)                             # "whoever holds the incident accepts"
    monkeypatch.setattr(policy, "MUST_HOLD", policy.MUST_HOLD | {"accept"})
    assert decide(waiting, "lod1", "accept", {})["pending"] == {}
    for other in ("mimt", "lod2"):
        with pytest.raises(PermissionError):
            decide(waiting, other, "accept", {})
    monkeypatch.setattr(policy, "PENDING_BLOCKS_APPROVAL", False)                           # "a waiting change does not block approval"
    assert decide(waiting, "lod1", "approve", {}) == {"status": "lod2"}
    monkeypatch.setitem(policy.WHO, "edit", {"mimt", "lod1"})                               # "1LOD may correct details too"
    assert decide(waiting, "lod1", "edit", {"priority": "3"})["details"]["priority"] == "3"

def test_email_updates_wait_for_a_person():
    i = inc("lod1", servicenow={"priority": "2 - High", "location": "United States"})
    first = emailed(i, {"priority": "1 - Critical", "location": "United States"})
    assert first == {"servicenow": i["servicenow"] | {"priority": "1 - Critical"}, "pending": {"priority": "1 - Critical"}}
    i |= first
    assert emailed(i, {"priority": "1 - Critical"}) == {}                                   # the same email again changes nothing
    assert emailed(i, {"root_cause": "disk"})["pending"] == {"priority": "1 - Critical", "root_cause": "disk"}  # updates add up
    assert emailed(i, {"priority": "2 - High"})["pending"] == {}                            # ServiceNow went back to what we hold
    assert decide(i, "mimt", "accept", {})["details"]["priority"] == "1 - Critical"
    assert decide(i, "mimt", "accept", {})["pending"] == {} and decide(i, "mimt", "dismiss", {}) == {"pending": {}}
    dismissed = i | {"pending": {}}
    assert emailed(dismissed, {"priority": "1 - Critical"}) == {}                           # a dismissed change is not offered twice
    mine = inc("lod1", details=D | {"location": "Canada"}, servicenow={"location": "United States"})
    assert emailed(mine, {"location": "Canada"})["pending"] == {}                           # ServiceNow caught up with MIMT's edit
    assert emailed(inc("closed"), {"priority": "1 - Critical"})["pending"] == {}            # logged, but a closed incident stays as it is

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
    (inc("lod2"), "lod1", "edit_draft", {"title": "x"}),                    # not the holder
    (inc("lod1"), "lod1", "edit_draft", {"status": "closed"}),              # unknown draft field
    (inc("lod1"), "lod1", "edit_draft", {"title": 5}),                      # a draft field is text
    (inc("lod1"), "mimt", "edit_draft", {"title": "x"}),
    (inc("lod1"), "lod1", "edit", {"priority": "1"}),                       # details are not the reviewer's to change
    (inc("lod1"), "mimt", "approve", {}),                                   # only a LOD ever holds the ticket
    (inc("lod1", pending={"priority": "1"}), "lod1", "approve", {}),        # a change from an email is waiting
    (inc("lod1", pending={"priority": "1"}), "lod1", "accept", {}),         # by assumption A4 only MIMT accepts
    (inc("lod1"), "mimt", "accept", {}),                                    # nothing is waiting
    (inc("lod1"), "mimt", "dismiss", {}),
    (inc("closed", pending={"priority": "1"}), "mimt", "accept", {}),
    (inc("drafting"), "mimt", "reassess", {}),                              # the agent holds it
    (inc("closed"), "mimt", "reassess", {}),
    (inc("lod1"), "lod1", "reassess", {}),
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
"""The whole backend against a real Postgres, with only the model, the mailbox and LeanIX faked. It empties the database it is pointed at."""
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

from backend import agents, api, db, evaluate, intake, leanix, llm, mailbox, policy
from backend.models import Assessment, Prose
from tests.test_workflow import D

CALLS = []
NO = {"explanation": "e", "met": False, "confidence": "High"}
YES = NO | {"met": True}
REAL_ASK = llm.ask
EMAIL = """Short description: Payments API down
Priority: 2 - High
State: In Progress
Location: United States
Description: Clients cannot log in.
Errors began at 07:24 PT.
Assigned to: someone we do not track
and their second line
Impact start: 2026-11-09 07:24 PT

Sent by ServiceNow
"""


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
    assert create(c, "INC9", app_codes="ABC0").status_code == 422                # a field of the wrong shape
    assert c.post("/api/incidents", json={"number": "INC9", "details": D}, headers=H("lod1")).status_code == 403
    inc = wait(c, "INC1", "lod1")
    assert inc["missing"] == [] and "priority" in act(c, "INC1", "mimt", "edit", priority=None).json()["missing"]
    act(c, "INC1", "mimt", "edit", priority="2 - High")
    assert inc["reportable"] and inc["draft"]["priority_rating"] == "P2 – High" and inc["draft"]["date_of_occurrence"] == "2026-11-09"
    assert inc["draft"]["pir"] == "TBC" and inc["previous_draft"] is None
    assert act(c, "INC1", "lod2", "approve").status_code == 403
    assert act(c, "NOPE", "lod1", "approve").status_code == 404 and c.get("/api/incidents/NOPE").status_code == 404
    cid = act(c, "INC1", "lod2", "comment", text="add detail").json()["comments"][0]["id"]
    assert act(c, "INC1", "lod1", "edit_draft", title="Edited", legal_entity="Edited").json()["draft"]["title"] == "Edited"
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
    assert [e["action"] for e in inc["events"]] == ["create", "assessing", "drafting", "edit", "edit", "comment", "edit_draft", "edit",
                                                    "redraft", "drafting", "resolve", "approve", "approve"]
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
    assert CALLS[before:] == ["Prose"] and inc["draft"]["title"]       # the rule called no assessment model; it is drafted all the same
    create(c, "INC3", priority="P1")
    inc = wait(c, "INC3", "lod1")
    assert inc["reportable"] and "rule" not in inc["assessment"] and inc["draft"]["priority_rating"] == "P1"  # AI agreed: no flag
    create(c, "INC30", location="New York, U.S.A.", priority="priority 1", incident_description="Q1NO")  # other spellings of both rules
    inc = wait(c, "INC30", "lod1")
    assert inc["reportable"] and inc["assessment"]["rule"].startswith("P1") and inc["draft"]  # AI said no: still reportable, flagged
    assert inc["assessment"]["data_system_impact"]["met"] is False
    assert CALLS[before:] == ["Prose", "Assessment", "Prose", "Assessment", "Prose"]   # both agents run on a P1
    create(c, "INC4", incident_description="Q1NO", location="no data found")   # unknown location still goes to the model
    inc = wait(c, "INC4", "lod1")
    assert inc["reportable"] is False and inc["assessment"]["operational_impact"]["met"] and inc["draft"]["title"]  # Q2 alone is not enough; drafted anyway
    assert act(c, "INC4", "lod1", "approve").json()["status"] == "lod2"
    inc = act(c, "INC4", "lod2", "override", note="it is").json()
    assert inc["reportable"] and inc["status"] == "lod1"               # the draft is already there, so it goes back to 1LOD


def test_assessment_assumptions_are_switches(c, monkeypatch):
    monkeypatch.setattr(policy, "DRAFT_EVERY_INCIDENT", False)         # "do not draft what is not reportable"
    monkeypatch.setattr(policy, "P1_ALWAYS_REPORTABLE", False)         # "a P1 is assessed like any other incident"
    monkeypatch.setattr(policy, "LOCATION_RULE", False)                # "the AI assesses every location"
    before = len(CALLS)
    create(c, "INC40", incident_description="Q1NO", priority="P1", location="Canada")
    inc = wait(c, "INC40", "lod1")
    assert inc["reportable"] is False and "rule" not in inc["assessment"] and inc["draft"] is None and CALLS[before:] == ["Assessment"]
    assert act(c, "INC40", "lod1", "override", note="it is").json()["status"] == "drafting"
    assert wait(c, "INC40", "lod1")["draft"]["title"]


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


def test_emails_create_and_update(c):
    assert intake.parse("INC8 opened", EMAIL) == ("INC8", {
        "incident_title": "Payments API down", "priority": "2 - High", "incident_status": "In Progress", "location": "United States",
        "incident_description": "Clients cannot log in.\nErrors began at 07:24 PT.",
        "incident_impact_start_time": "2026-11-09 07:24 PT"})
    update = EMAIL.replace("2 - High", "1 - Critical") + "Root cause: disk full\n"
    inbox = [(1, "INC8 opened", EMAIL), (2, "Out of office", "back Monday"), (3, "INC8 updated", update)]
    mailbox.unread, mailbox.mark_read = lambda: list(inbox[:2]), lambda id: inbox.remove(next(m for m in inbox if m[0] == id))
    intake.collect()
    assert [m[0] for m in inbox] == [3]                                # the incident email and the stray one are both marked read
    inc = wait(c, "INC8", "lod1")                                      # created, assessed and drafted with nobody touching it
    assert inc["reportable"] and inc["draft"]["legal_entity"] == "TBC" and inc["events"][0]["role"] == "servicenow"
    assert act(c, "INC8", "mimt", "edit", legal_entity="CNB").json()["details"]["legal_entity"] == "CNB"
    mailbox.unread = lambda: list(inbox)
    intake.collect()
    intake.ingest("INC8 updated", update)                              # the same email delivered twice
    inc = c.get("/api/incidents/INC8").json()
    assert inc["pending"] == {"priority": "1 - Critical", "root_cause": "disk full"}     # shown, not applied
    assert inc["details"]["priority"] == "2 - High" and [e["action"] for e in inc["events"]].count("email") == 1  # a repeat is a no-op
    assert act(c, "INC8", "lod1", "approve").status_code == 403                          # not while an update waits for MIMT
    inc = act(c, "INC8", "mimt", "accept").json()
    assert inc["pending"] == {} and inc["details"]["priority"] == "1 - Critical" and inc["details"]["legal_entity"] == "CNB"
    assert inc["status"] == "lod1" and len(inc["assessment"]) == 4                       # accepting re-assessed nothing
    before = len(CALLS)
    assert act(c, "INC8", "mimt", "reassess").json()["status"] == "assessing"
    inc = wait(c, "INC8", "lod1")
    assert inc["reportable"] and inc["draft"]["priority_rating"] == "P1 – Critical"
    assert CALLS[before:] == ["Assessment", "Prose"] and inc["draft"]["legal_entity"] == "CNB"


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


def test_evaluate_scores_a_model_and_prompt(c, tmp_path):
    cases = tmp_path / "cases.jsonl"
    cases.write_text("\n".join(json.dumps({"number": n, "details": D | d, "reportable": r}) for n, d, r in [
        ("INC1", {}, True), ("INC2", {"location": "Canada"}, False),
        ("INC3", {"incident_description": "Q1NO"}, True)]))              # the fake model gets this one wrong
    assert evaluate.run(cases) == 2 / 3
    answers = [json.loads(line) for line in (tmp_path / "cases.test.jsonl").read_text().splitlines()]
    assert [a["got"] for a in answers] == [True, False, False] and answers[0]["by"] == "fake" and answers[2]["draft"]["title"]
    assert c.get("/api/incidents/INC3").json()["status"] == "lod1"     # the incident of that number in the database is untouched
```
