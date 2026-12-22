"""Parse one ServiceNow incident notification email (subject and body) into incident fields.

Pure function of subject and body: attachments are never an input, no model is
called and nothing is read from a mailbox, database or file (D-46, D-79).
The body may be HTML or plain text. Every template difference is a row in the
tables below, never a branch in the code: a new label is one new line.
An email with no anchor label is not a ServiceNow notification and gives None.
"""
import logging
import re
from dataclasses import dataclass, fields
from html.parser import HTMLParser

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ParsedEmail:
    """D-68 parsed fields; a field not found in the email is an empty string."""

    incident_number: str = ""
    title: str = ""
    type: str = ""
    priority: str = ""
    technology_impact_start: str = ""
    business_impact_start: str = ""
    line_of_business: str = ""
    location: str = ""
    impacted_applications: str = ""
    incident_manager_name: str = ""
    description: str = ""
    current_status: str = ""
    business_impact: str = ""
    technology_impact_recovered: str = ""
    business_impact_recovered: str = ""
    change_related: str = ""
    resolving_group: str = ""
    root_cause: str = ""
    affected_users: str = ""
    service_status: str = ""
    known_impacts: str = ""


# Label as ServiceNow prints it (lower case, no colon) -> field.
# First block: the "Major Incident Management Communication" template (late 2025 on).
# Second block: the older "UPDATE #n / EXECUTIVE SUMMARY" template (mid 2025).
FIELD_OF_LABEL = {
    "incident number": "incident_number",
    "priority": "priority",
    "service status": "service_status",
    "line of business": "line_of_business",
    "location": "location",
    "impacted applications": "impacted_applications",
    "change related": "change_related",
    "incident status": "current_status",
    "incident description": "description",
    "business impact": "business_impact",
    "business impacted": "business_impact",
    "technology impact start": "technology_impact_start",
    "business impact start": "business_impact_start",
    "technology impact recovered": "technology_impact_recovered",
    "business impact recovered": "business_impact_recovered",
    "resolving group": "resolving_group",
    "incident manager(s)": "incident_manager_name",

    "impacted services": "impacted_applications",
    "executive summary": "description",
    "impact statement": "business_impact",
    "business impact end": "business_impact_recovered",
    "incident manager": "incident_manager_name",
}
# type, root_cause, affected_users and known_impacts have no label in either template: ServiceNow does not send them.
# Fields whose value is every line up to the next label; every other field is one line.
MULTILINE = {"description", "current_status", "business_impact"}
# Labels that end the value before them and are not output (FR-009).
SKIPPED = {
    "historical status update", "historical status updates", "dates and reporting details",
    "for full record of the incident", "resolution", "timeline", "incident response team engaged",
    "major incident response team engaged", "senior leadership team notified", "mirt start", "mirt end",
}
# One of these labels marks a ServiceNow notification (D-179), one per template.
ANCHORS = {"technology impact start", "executive summary"}
# Start of the footer: the notification ends here, so an older email quoted below is never read.
FOOTER = ("contact the smo", "for questions, please contact", "ref:msg", "copyright")

SUBJECT_MAX = 500  # cap before matching so a hostile subject cannot cost much
INCIDENT = re.compile(r"INC\d+")
SUBJECT_PRIORITY = re.compile(r"\bP(?:riority\s*)?(\d)", re.I)
HTML = re.compile(r"<(?:html|body|table|td|div)[\s>]", re.I)
IMAGE = re.compile(r"\[cid:[^\]]*\]")  # how Outlook writes an inline image in plain text
BLOCK = {"p", "div", "br", "tr", "td", "th", "table", "li", "h1", "h2", "h3", "h4", "h5", "h6"}
UNSEEN = {"head", "style", "script"}
# Plain text puts a whole table row on one line ("Incident Number: INC1  Priority: 2 - High"); a row breaks before each label.
ROW = re.compile(r"\s+(?=(?:%s)\s*:)" % "|".join(map(re.escape, [*FIELD_OF_LABEL, *SKIPPED])), re.I)


class _Text(HTMLParser):
    """HTML to text with a line break at every table cell and block, so a label and its value are separate lines."""

    def __init__(self):
        super().__init__()
        self.parts, self.unseen = [], 0

    def handle_starttag(self, tag, attrs):
        self.unseen += tag in UNSEEN
        self.parts.append("\n" * (tag in BLOCK))

    def handle_endtag(self, tag):
        self.unseen -= tag in UNSEEN
        self.parts.append("\n" * (tag in BLOCK))

    def handle_data(self, data):
        if not self.unseen:
            self.parts.append(re.sub(r"\s+", " ", data))


def _lines(body):
    """The body as clean lines: tags, image marks and repeated spaces removed. Blank lines are kept as paragraph breaks."""
    if HTML.search(body):
        text = _Text()
        text.feed(body)
        body = "".join(text.parts)
    lines = [" ".join(IMAGE.sub("", line).split()) for line in body.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    return [cell for line in lines for cell in (ROW.split(line) if _label_of(line) else [line])]


def _label_of(line):
    """(label, inline value) when the line opens with a known label, else None."""
    head, _, rest = line.partition(":")
    label, rest = head.strip().lower(), rest.strip()
    # A multi-line field's label is always alone on its line. "Business Impact: none yet" inside a status update is text.
    if label in SKIPPED or label in FIELD_OF_LABEL and not (rest and FIELD_OF_LABEL[label] in MULTILINE):
        return label, rest
    return None


def _collect(lines):
    """Each label of the first ServiceNow notification in the body with its value lines, or None when there is none."""
    hits = [_label_of(line) for line in lines]
    anchor = next((i for i, hit in enumerate(hits) if hit and hit[0] in ANCHORS), None)
    if anchor is None:
        return None
    # The notification runs from the "Subject:" line of the reply header above it (or the top) to its footer.
    start = max((i for i in range(anchor) if lines[i].lower().startswith("subject:")), default=0)
    end = next((i for i in range(anchor, len(lines)) if lines[i].lower().startswith(FOOTER)), len(lines))
    found, label = {}, None
    for line, hit in zip(lines[start:end], hits[start:end]):
        if hit and hit[0] not in found:  # a label seen before is ordinary text the second time
            label = hit[0]
            found[label] = [hit[1]]
        elif label:
            found[label].append(line)
    return found


def parse_email(subject, body):
    """Return a ParsedEmail, or None when the email is not a ServiceNow incident notification.

    A mandatory field missing from the email is returned empty; this never
    raises and logs no warning, because the warning is shown by the
    incident-records step (D-47).
    """
    found = _collect(_lines(body))
    subject = subject[:SUBJECT_MAX]
    values = dict.fromkeys((f.name for f in fields(ParsedEmail)), "")
    for label, lines in (found or {}).items():
        field = FIELD_OF_LABEL.get(label)
        if not field or values[field]:
            continue
        if field in MULTILINE:
            values[field] = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
        else:  # the first non-empty line, unless that line is itself a label we do not know
            first = next(filter(None, lines), "")
            values[field] = "" if first.endswith(":") else first
    in_subject = INCIDENT.search(subject)
    number = INCIDENT.search(values["incident_number"]) or in_subject
    if found is None or not number:
        logger.info("Email skipped: not a ServiceNow incident notification")
        return None
    values["incident_number"] = number.group()
    if in_subject:  # the subject reads "<state> <priority> - <number> - <title>"
        values["title"] = subject[in_subject.end():].strip(" -\u2013:|")
    priority = SUBJECT_PRIORITY.search(subject)
    if not values["priority"] and priority:
        values["priority"] = f"P{priority.group(1)}"
    empty = [name for name, value in values.items() if not value]
    logger.debug("Email parsed; fields not found: %s", ", ".join(empty) or "none")
    return ParsedEmail(**values)
