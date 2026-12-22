# ServiceNow email layouts seen in the real sample data (Dec 22, 2026)

Read from the real `.msg` samples under `data/INC*/`. Labels only; no incident content is kept here.
This replaces assumption A13 ("the labels are guesses") in the backend-v2 architecture.

## What is in the sample folders

One folder per incident holds the whole manual lifecycle, so three different kinds of email are mixed:

| Kind | Example file names | Is it intake? |
|---|---|---|
| ServiceNow notification, current template | `Incident Notification.msg`, `Incident Resolved email notification.msg` | Yes |
| ServiceNow notification, older template (mid 2025), usually forwarded | `RE ***Elevated P3 - Update#1 ...` | Yes, for historical incidents only |
| Regulator notification draft passed between reviewers | `RE REVIEW - Regulatory Technology and Cyber Security Notification ...`, `MIMT Draft Template.msg`, `1LOD Review.msg`, `2LOD Review.msg`, `Reg Notified.msg` | No. This is what the drafting agent must produce, so it is evaluation data for drafting. |

A review thread often quotes the ServiceNow notification at the bottom, under an Outlook reply header (`From:` / `Sent:` / `Subject:`).

Sender of the real notifications: `Colleague Services <cnb@service-now.com>`.

## Current template: "Major Incident Management Communication"

Subject: `***NEW*** P2 INC0000000 - <title>`, `***Updated Resolved*** P1 - INC0000000 - <title>`, `P2 - INC0000000 - CNB - <title>`.

Body, in order:
- Banner line: `NEW - <title>`, `UPDATE - CNB - <title>` or `RESOLVED - <title>`
- `Incident Number:` and `Priority:` on the same table row (`2 - High`). In the plain-text body that row is one line, so the parser breaks a row before each known label.
- `Service Status:` an icon, then `Outage`, `Degradation` or `Resolved`
- `Line of Business:` (often blank), `Location:`, `Impacted Applications:`, `Change Related:`
- `For full record of the incident: INC...`
- `Incident Status` heading, no colon. Free text with its own bold sub-labels (`Update :`, `Key Points:`, `Expected Disruption:`, `Next Steps:`)
- `Incident Description` heading, free text
- `Business Impact` or `Business Impacted` heading, free text with sub-labels (`Colleague Impact:`, `Client Impact:`)
- `Historical Status Update` or `Historical Status Updates`: a table of time and text. Not in a NEW email.
- `Dates and Reporting Details`: `Technology Impact Start:`, `Business Impact Start:`, `Technology Impact Recovered:`, `Business Impact Recovered:`, `Resolving Group:`, `Incident Manager(s):`
- Footer: `Contact the SMO - Major Incident Management ...`, `Copyright ...`, `Ref:MSG...`

Not in this template: Type, Root Cause, Legal Entity, PIR, Management Actions, Executive Lead.

## Older template (mid 2025)

Subject: `***Elevated P3 - Update#1 - INC0000000 - <title>`, `***RESOLVED*** P2 - INC0000000 - <title>`.

Body, in order:
- `UPDATE #1 - INC...` or `RESOLVED - INC...`, then `PRIORITY - 3 - Moderate` (no colon)
- `INC0000000: <title>` (no "Incident Number" label)
- `IMPACTED SERVICES:`
- Two-column date cells, label above value: `BUSINESS IMPACT START:`, `BUSINESS IMPACT END:`, `INCIDENT RESPONSE TEAM ENGAGED:`, `MAJOR INCIDENT RESPONSE TEAM ENGAGED:`, `SENIOR LEADERSHIP TEAM NOTIFIED:`, `MIRT START:`, `MIRT END:`
- `EXECUTIVE SUMMARY:` free text
- `IMPACT STATEMENT:` free text with sub-labels (`Impact:`, application names ending in a colon)
- `RESOLUTION:` and `TIMELINE:` (table), in resolved emails
- `Incident Manager: <name>`
- Footer: `For questions, please contact the SMO - Incident Management team.`, `Ref:MSG...`

## Regulator notification draft (not intake)

`Regulatory Technology and Cyber Security Notification` table: Title, Current Status, Date of Occurrence, Type, Incident Number, Legal Entity, Priority Rating, Description, Impact (Financial/Non-Financial), Management Actions, Root Cause, PIR, Incident Executive Lead Name and Contact.

## Parser rules that follow from this

- Only the two ServiceNow templates are parsed. The anchor is `Technology Impact Start` (current) or `Executive Summary` (older).
- In a thread, only the first ServiceNow notification is read: from the reply header's `Subject:` line above it to its footer.
- Labels are data: label → field, labels that end a value but are not output, footer starts. A template change is a new row.
- A free-text field's label is always alone on its line. A sentence such as "Business Impact: none yet" inside a status update is text.
- A one-line field with no value is blank; the next label is never taken as its value.
- Title and, when the body has no `Priority:` label, priority come from the subject.
- `type`, `root_cause`, `affected_users` and `known_impacts` have no source in a ServiceNow email. Open question for the business: where Type comes from (Service Status, the reviewer, or the drafting agent).
- HTML body is preferred over plain text because table cells are explicit.

## What the old parser did on the 30 ServiceNow copies (Dec 22)

- `type` empty on every direct ServiceNow email: ServiceNow does not send it.
- `priority` empty on direct emails: it shares a line with `Incident Number`.
- `business_impact` empty where the heading is `Business Impacted`; that text went into `description` instead.
- 6 emails "not in format": all on the older template (INC0534764, INC0535997, INC0536504, INC0540513, INC0563724).
- The review threads that "parsed cleanly" were filled from the regulator draft at the top of the thread, not from ServiceNow.

## How accuracy is checked

- `tests/real_email_report.py data` prints, per field, how many emails had it filled, blank in the email, or absent from the email, plus label-shaped text the tables do not know. No email content is printed.
- `--save expected` writes each parse to a local, git-ignored folder; a person checks each file against the email once.
- `--check expected` compares later parses with the checked files and prints only the names of fields that differ.
