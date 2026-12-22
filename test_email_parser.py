"""The parser against the three shapes real emails take. All content here is invented; only the layout is real."""
from backend.email_parser import parse_email

# Template since late 2025, as plain text: one table cell per line.
CURRENT = """Major Incident Management Communication
UPDATE - CNB - Payment files are delayed
Incident Number:
INC0000001
Priority:
2 - High
Service Status:
[cid:image003.png@01DC]
Degradation
Line of Business:
Location:
United States
Impacted Applications:
Example App - PRD
Change Related:
No
For full record of the incident: INC0000001.
Incident Status
Update : Teams are restarting the service.

Key Points:
Business Impact: none confirmed yet.
Next Steps: The next update is at 8:00 AM PT.
Incident Description
Payment files stopped at 05:00 AM PT.
Business Impacted
Colleague Impact:
Branches cannot send files.
Historical Status Update
1/22/2026 19:33
Raised to a P2
Dates and Reporting Details
Technology Impact Start:
2026-01-22 11:07:00 AM PST
Business Impact Start:
2026-01-22 01:02:00 PM PST
Technology Impact Recovered:
Business Impact Recovered:
Resolving Group:
Example Group
Incident Manager(s):
Alex Example
Contact the SMO - Major Incident Management if you have questions or concerns
Copyright 2025
Ref:MSG1_abc
"""

# The same template as HTML: label and value are separate cells, or share one cell.
CURRENT_HTML = """<html><head><style>td {color: red}</style></head><body><table>
<tr><td><b>Incident Number:</b></td><td>INC0000001</td><td><b>Priority:</b></td><td>2 - High</td></tr>
<tr><td><b>Service Status:</b></td><td><img src="cid:x"> Degradation</td></tr>
<tr><td><b>Line of Business:</b></td><td></td></tr>
<tr><td><b>Location:</b> United&nbsp;States</td></tr>
<tr><td><b>Incident Status</b></td></tr><tr><td>Teams are restarting<br>the service.</td></tr>
<tr><td><b>Incident Description</b></td></tr><tr><td>Payment files stopped.</td></tr>
<tr><td><b>Dates and Reporting Details</b></td></tr>
<tr><td>Technology Impact Start:</td><td>2026-01-22 11:07:00 AM PST</td></tr>
<tr><td>Incident Manager(s):</td><td>Alex Example</td></tr>
<tr><td>Contact the SMO - Major Incident Management</td></tr></table></body></html>"""

# Template of mid 2025, forwarded: a reply header above, no "Incident Number" label, upper-case labels.
OLDER = """Looks reportable to me.
From: Someone
Sent: Friday, June 13, 2025 7:23 AM
Subject: ***Elevated P3 - Update#1 - INC0000002 - Wires are not processing
UPDATE #1 - INC0000002
PRIORITY - 3 - Moderate
INC0000002: Wires are not processing
IMPACTED SERVICES: Example Service (formerly Other)
BUSINESS IMPACT START:
2025-06-13 05:00:00 AM PDT
INCIDENT RESPONSE TEAM ENGAGED:
2025-06-13 05:15:12 AM PDT
BUSINESS IMPACT END:
MIRT END:
2025-06-13 08:46:53 AM PDT
EXECUTIVE SUMMARY:
Wires are not getting a response.
IMPACT STATEMENT:
Impact:
-Domestic wires were delayed - cutoff is 3:45 PM PT
RESOLUTION:
The vendor will explain.
TIMELINE:
2025-06-13 09:06:00 AM
Incident was resolved
Incident Manager: Alex Example
For questions, please contact the SMO - Incident Management team.
"""

# What reviewers send each other: the regulator notification draft with the ServiceNow email quoted below it.
THREAD = """Please review the draft.
Regulatory Technology and Cyber Security Notification
Title:
A human-written title
Incident Number:
INC0000001
Description:
A human-written description that must not reach the parsed incident.
From: Colleague Services
Subject: P2 - INC0000001 - CNB - Payment files are delayed
""" + CURRENT + """From: Colleague Services
Subject: an older update quoted below
Incident Number:
INC0000001
Location:
Canada
Technology Impact Start:
1999-01-01
"""


def test_current_template():
    email = parse_email("***UPDATE*** P2 - INC0000001 - CNB - Payment files are delayed", CURRENT)
    assert email.incident_number == "INC0000001"
    assert email.title == "CNB - Payment files are delayed"
    assert email.priority == "2 - High"
    assert email.service_status == "Degradation"  # the image mark is not the value
    assert email.line_of_business == ""  # blank in the email; the next label is not taken as its value
    assert email.location == "United States"
    assert email.change_related == "No"
    # sub-labels and a sentence that opens like a label stay inside the status
    assert email.current_status.startswith("Update : Teams") and "Business Impact: none confirmed yet." in email.current_status
    assert email.current_status.endswith("8:00 AM PT.")
    assert email.description == "Payment files stopped at 05:00 AM PT."
    assert email.business_impact == "Colleague Impact:\nBranches cannot send files."  # the history table is not part of it
    assert email.technology_impact_start == "2026-01-22 11:07:00 AM PST"
    assert email.technology_impact_recovered == "" and email.business_impact_recovered == ""
    assert email.resolving_group == "Example Group"
    assert email.incident_manager_name == "Alex Example"  # the footer is not part of it


def test_current_template_as_html():
    email = parse_email("P2 - INC0000001 - Payment files are delayed", CURRENT_HTML)
    assert (email.incident_number, email.priority, email.service_status) == ("INC0000001", "2 - High", "Degradation")
    assert (email.line_of_business, email.location) == ("", "United States")
    assert email.current_status == "Teams are restarting\nthe service."
    assert email.description == "Payment files stopped."
    assert email.incident_manager_name == "Alex Example"


def test_older_template():
    email = parse_email("RE: ***Elevated P3 - Update#1 - INC0000002 - Wires are not processing", OLDER)
    assert (email.incident_number, email.title, email.priority) == ("INC0000002", "Wires are not processing", "P3")
    assert email.impacted_applications == "Example Service (formerly Other)"
    assert email.business_impact_start == "2025-06-13 05:00:00 AM PDT"
    assert email.business_impact_recovered == ""  # blank: "MIRT END:" is a label, not its value
    assert email.description == "Wires are not getting a response."
    assert email.business_impact == "Impact:\n-Domestic wires were delayed - cutoff is 3:45 PM PT"
    assert email.incident_manager_name == "Alex Example"


def test_thread_reads_only_the_first_servicenow_notification():
    email = parse_email("RE: REVIEW - Regulatory Notification - Priority 2 - INC0000001 - CNB - Payment files", THREAD)
    assert email.description == "Payment files stopped at 05:00 AM PT."
    assert email.location == "United States"
    assert email.technology_impact_start == "2026-01-22 11:07:00 AM PST"


def test_not_a_servicenow_notification():
    assert parse_email("RE: REVIEW - INC0000001", THREAD.split("From:")[0]) is None  # the regulator draft alone
    assert parse_email("Lunch?", "Technology Impact Start:\n2026-01-22") is None  # no incident number anywhere


def test_plain_text_table_row_on_one_line():
    body = "Incident Number:\tINC0000001\tPriority:\t2 - High\nService Status:\t\tOutage\nLine of Business:\t\nLocation:\tUnited States\n" \
           "Incident Status\nPriority: still 2 for now.\nTechnology Impact Start:\t2026-01-22 11:07:00 AM PST\n"
    email = parse_email("***NEW*** P2 INC0000001 - Payment files are delayed", body)
    assert (email.incident_number, email.priority) == ("INC0000001", "2 - High")  # not "INC0000001 Priority: 2 - High"
    assert (email.service_status, email.line_of_business, email.location) == ("Outage", "", "United States")
    assert email.current_status == "Priority: still 2 for now."
