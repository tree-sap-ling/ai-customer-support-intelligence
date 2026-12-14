"""Synthetic support tickets, CSV ingestion and offline validation.

Standard library only. No third-party dependencies.
"""

from __future__ import annotations

import csv
import random
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import List, Tuple

REQUIRED_COLUMNS = ["ticket_id", "created_at", "subject", "message", "channel"]
CHANNELS = ["email", "chat", "web_form", "phone"]
TIMESTAMP_FORMAT = "%Y-%m-%dT%H:%M:%SZ"

# Demo generation defaults (documented fixed seed).
DEMO_COUNT = 200
DEMO_SEED = 20260314
DEMO_PATH = "data/demo_tickets.csv"


class DataValidationError(Exception):
    """Raised when ingested ticket data fails validation."""


@dataclass
class Ticket:
    ticket_id: str
    created_at: str
    subject: str
    message: str
    channel: str


def validate_timestamp(value: str) -> bool:
    try:
        datetime.strptime(value, TIMESTAMP_FORMAT)
        return True
    except (ValueError, TypeError):
        return False


def read_tickets(path: str) -> List[Ticket]:
    """Read and validate a ticket CSV.

    Raises DataValidationError for a missing file, missing columns, an empty
    dataset, empty IDs, duplicate ticket IDs, malformed timestamps, or empty
    subject/message. Duplicate IDs are rejected, not silently dropped.
    """
    try:
        with open(path, newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            fieldnames = reader.fieldnames or []
            missing = [c for c in REQUIRED_COLUMNS if c not in fieldnames]
            if missing:
                raise DataValidationError(f"missing required columns: {', '.join(missing)}")

            tickets: List[Ticket] = []
            seen = set()
            for line_number, row in enumerate(reader, start=2):
                ticket_id = (row.get("ticket_id") or "").strip()
                if not ticket_id:
                    raise DataValidationError(f"empty ticket_id at line {line_number}")
                if ticket_id in seen:
                    raise DataValidationError(
                        f"duplicate ticket_id {ticket_id!r} at line {line_number}"
                    )
                seen.add(ticket_id)

                created_at = (row.get("created_at") or "").strip()
                if not validate_timestamp(created_at):
                    raise DataValidationError(
                        f"malformed timestamp {created_at!r} at line {line_number}"
                    )

                subject = (row.get("subject") or "").strip()
                message = (row.get("message") or "").strip()
                if not subject or not message:
                    raise DataValidationError(f"empty subject or message at line {line_number}")

                tickets.append(
                    Ticket(
                        ticket_id=ticket_id,
                        created_at=created_at,
                        subject=subject,
                        message=message,
                        channel=(row.get("channel") or "").strip(),
                    )
                )

            if not tickets:
                raise DataValidationError("dataset is empty")
            return tickets
    except FileNotFoundError as exc:
        raise DataValidationError(f"file not found: {path}") from exc


# --- Deterministic synthetic generation -----------------------------------

# Eight taxonomy categories, in canonical order.
CATEGORIES = [
    "Authentication",
    "Billing",
    "Performance",
    "Integrations",
    "Product Functionality",
    "Usability",
    "Feature Request",
    "Other",
]

# Realistic relative weights (roughly how often each area appears in a demo
# support queue). Coverage of all categories is additionally guaranteed
# explicitly during generation.
CATEGORY_WEIGHTS = {
    "Authentication": 0.16,
    "Billing": 0.12,
    "Performance": 0.12,
    "Integrations": 0.12,
    "Product Functionality": 0.20,
    "Usability": 0.12,
    "Feature Request": 0.10,
    "Other": 0.06,
}

# Pain points: (category, subcategory_code, subject, body).
# The same underlying issue appears with several different surface wordings so
# recurring problems are recognisable without repeating text verbatim.
_PAIN_POINTS: List[Tuple[str, str, str, str]] = [
    # Authentication
    ("Authentication", "AUTH-LOGIN", "Cannot log in", "I can't log in to my account even after resetting my password."),
    ("Authentication", "AUTH-LOGIN", "Sign-in rejected", "The sign-in page says invalid credentials for a password I know is correct."),
    ("Authentication", "AUTH-RECOVERY", "Account locked", "My account is locked and the password reset email never arrives."),
    ("Authentication", "AUTH-SSO", "SSO broken", "Our Okta SSO stopped working and nobody on the team can reach the workspace."),
    ("Authentication", "AUTH-SSO", "SAML error", "SAML login returns an error right after the identity provider step."),
    ("Authentication", "AUTH-2FA", "2FA rejected", "The authenticator code is rejected every time and there is no fallback."),
    ("Authentication", "AUTH-2FA", "2FA setup stuck", "Two-factor setup will not complete and the QR code never appears."),
    ("Authentication", "AUTH-SESSION", "Frequent logouts", "I keep getting logged out after a couple of minutes and lose my work."),
    ("Authentication", "AUTH-SESSION", "Session expires", "My session expires far too quickly even though I stay active."),
    # Billing
    ("Billing", "BILL-INVOICE", "Invoice total wrong", "The invoice lists a different total than the plan we are on."),
    ("Billing", "BILL-INVOICE", "Receipt incomplete", "Our receipt is missing the company name and tax number."),
    ("Billing", "BILL-PAYMENT", "Charged twice", "I was charged twice for the same billing period."),
    ("Billing", "BILL-PAYMENT", "Card declined", "The card on file was declined even though it works elsewhere."),
    ("Billing", "BILL-REFUND", "Refund after cancel", "We cancelled last week but were still billed, so I'd like a refund."),
    ("Billing", "BILL-REFUND", "Refund unused service", "Please refund the last invoice because the service went unused."),
    ("Billing", "BILL-PLAN", "Add seats", "I want to add three seats but cannot find where to do that."),
    ("Billing", "BILL-PLAN", "Change billing cycle", "How do I downgrade from annual to monthly billing?"),
    ("Billing", "BILL-PRICING", "Pricing question", "Could you send over pricing for a team of about twenty people?"),
    # Performance
    ("Performance", "PERF-SLOW", "Dashboard slow", "The main dashboard takes about 40 seconds to load every morning."),
    ("Performance", "PERF-SLOW", "Reports slow", "Reports are noticeably slow and sometimes take minutes to open."),
    ("Performance", "PERF-TIMEOUT", "Report times out", "Generating a monthly report times out and returns an error."),
    ("Performance", "PERF-TIMEOUT", "Export times out", "Large exports time out before the file is produced."),
    ("Performance", "PERF-OUTAGE", "Service unavailable", "The app has been unavailable since 9am and our whole team is blocked."),
    ("Performance", "PERF-OUTAGE", "Cannot reach service", "We cannot reach the service at all and the status page is blank."),
    ("Performance", "PERF-LAG", "Sync lag", "Data in the dashboard is lagging behind the source system by several hours."),
    ("Performance", "PERF-RESOURCE", "Storage quota", "We hit a storage quota error although our plan should have room to spare."),
    # Integrations
    ("Integrations", "INT-SYNC", "CRM sync stopped", "New Salesforce records are not appearing in FlowBoard since yesterday."),
    ("Integrations", "INT-SYNC", "Sync stale", "Our CRM sync stopped and the last successful update was three days ago."),
    ("Integrations", "INT-API", "API 401", "The public API started returning 401 errors though the key has not changed."),
    ("Integrations", "INT-API", "API pagination", "API pagination is inconsistent and some records are skipped."),
    ("Integrations", "INT-WEBHOOK", "Webhooks silent", "Outbound webhooks stopped delivering yesterday."),
    ("Integrations", "INT-WEBHOOK", "Duplicate webhooks", "Webhooks are firing twice for the same event."),
    ("Integrations", "INT-EXPORT", "CSV import fails", "Uploading a CSV of contacts fails partway with a mapping error."),
    ("Integrations", "INT-EXPORT", "Import column order", "The import preview shows the columns in the wrong order."),
    ("Integrations", "INT-THIRD-PARTY", "Vendor outage", "Our email delivery partner is down and FlowBoard notifications are affected."),
    # Product Functionality
    ("Product Functionality", "FUNC-CREATE", "Cannot create project", "The 'New project' button does nothing and shows no error."),
    ("Product Functionality", "FUNC-CREATE", "Task form closes", "I cannot create a task and the form silently closes."),
    ("Product Functionality", "FUNC-EDIT", "Edits not saved", "Changes to a task description disappear after I refresh."),
    ("Product Functionality", "FUNC-EDIT", "Custom fields lost", "Edits to custom fields are not saved for some records."),
    ("Product Functionality", "FUNC-DELETE", "Cannot delete", "I am unable to archive or delete projects we no longer use."),
    ("Product Functionality", "FUNC-DELETE", "Archive option missing", "The archive option is missing for older items."),
    ("Product Functionality", "FUNC-SEARCH", "Search wrong results", "Searching for a client by name returns unrelated results."),
    ("Product Functionality", "FUNC-SEARCH", "Filters reset", "Filters reset every time I run a search."),
    ("Product Functionality", "FUNC-NOTIFY", "Notifications missing", "I stopped receiving assignment notifications."),
    ("Product Functionality", "FUNC-NOTIFY", "Duplicate notifications", "Duplicate email notifications arrive for every change."),
    ("Product Functionality", "FUNC-REPORT", "Report mismatch", "The revenue report total differs from the dashboard."),
    ("Product Functionality", "FUNC-REPORT", "Empty chart", "One chart shows zero values even though the table has data."),
    ("Product Functionality", "FUNC-WORKFLOW", "Automation stopped", "The rule that moves tasks on deadline stopped running."),
    ("Product Functionality", "FUNC-WORKFLOW", "Wrong assignee", "Our automation runs but assigns the wrong owner."),
    # Usability
    ("Usability", "UX-NAVIGATION", "Cannot find export", "I cannot find the export button anywhere in the menu."),
    ("Usability", "UX-NAVIGATION", "Settings moved", "The settings page moved and our team cannot locate billing."),
    ("Usability", "UX-ONBOARDING", "Onboarding confusing", "New team members cannot figure out how to create a first project."),
    ("Usability", "UX-ONBOARDING", "Wizard skips step", "The setup wizard skips the step that imports contacts."),
    ("Usability", "UX-ACCESSIBILITY", "Screen reader", "The main navigation is not announced correctly by VoiceOver."),
    ("Usability", "UX-ACCESSIBILITY", "Keyboard trap", "Keyboard focus gets trapped in the modal dialog."),
    ("Usability", "UX-LANGUAGE", "Date format", "Dates show as MM/DD/YYYY but we need DD/MM/YYYY."),
    ("Usability", "UX-LANGUAGE", "Currency format", "Currency is always USD and cannot be changed to EUR."),
    ("Usability", "UX-CONFUSING", "Vague error message", "Failures just say 'something went wrong' with no detail."),
    ("Usability", "UX-CONFUSING", "Unclear field error", "The error message does not say which field is invalid."),
    # Feature Request
    ("Feature Request", "FR-ENHANCE", "Dark mode", "It would be great to have a dark theme for late-night work."),
    ("Feature Request", "FR-ENHANCE", "Bulk edit", "We need a way to edit many records at once instead of one by one."),
    ("Feature Request", "FR-INTEGRATION", "Slack integration", "Could you add a native Slack integration for notifications?"),
    ("Feature Request", "FR-EXPORT", "Custom export", "We would like to export reports in a custom CSV layout."),
    ("Feature Request", "FR-NEW", "Mobile app", "It would help to have a mobile app for approving requests."),
    # Other
    ("Other", "OTHER-GENERAL", "General question", "Could you clarify how the retention policy works for archived projects?"),
    ("Other", "OTHER-SECURITY", "Security question", "We would like to review the data processing agreement before renewing."),
    ("Other", "OTHER-DATA", "Data export request", "Please send a copy of the data you hold for our account."),
    ("Other", "OTHER-COMPLIMENT", "Positive feedback", "The new reporting view is excellent and our weekly review is much faster."),
    ("Other", "OTHER-UNKNOWN", "Unclear request", "Something is odd with our account but I cannot tell you more yet."),
]

_OPENERS = [
    "Hello team,", "Hi there,", "Good morning,", "Hey,", "Support,",
    "I hope you are well.", "Quick question.", "Reporting an issue.",
    "I'm really frustrated.", "This is getting ridiculous.",
    "Third time writing about this.", "Thanks so much!", "You folks are great.",
    "Really appreciate the help.", "Loving the product overall.",
]
_CLOSERS = [
    "Thanks.", "Best regards", "Cheers", "Let me know.", "Thanks in advance.",
    "Please fix this ASAP.", "I need this resolved today.",
    "This is hurting our team.", "We're considering alternatives.",
    "This is blocking us completely.",
]
_WORD_SWAPS = [
    ("can't", "cannot"), ("cannot", "can't"), ("really", "very"),
    ("very", "really"), ("issue", "problem"), ("problem", "issue"),
    ("need", "would like"), ("would like", "need"), ("thanks", "thank you"),
]


def _render(body: str, rng: random.Random) -> str:
    opener = rng.choice(_OPENERS)
    closer = rng.choice(_CLOSERS)
    text = f"{opener} {body} {closer}"
    for old, new in _WORD_SWAPS:
        if old in text and rng.random() < 0.35:
            text = text.replace(old, new, 1)
    return text


def _assign_categories(count: int, rng: random.Random) -> List[str]:
    """Return `count` category names covering all categories at least once."""
    categories = list(CATEGORIES)
    rng.shuffle(categories)
    assigned = categories[:min(len(categories), count)]
    remaining = count - len(assigned)
    pool = []
    weights = []
    for name in CATEGORIES:
        pool.append(name)
        weights.append(CATEGORY_WEIGHTS[name])
    for _ in range(remaining):
        assigned.append(rng.choices(pool, weights=weights, k=1)[0])
    rng.shuffle(assigned)
    return assigned


def generate_tickets(count: int, seed: int) -> List[Ticket]:
    """Generate reproducible synthetic tickets with unique texts.

    Guarantees:
    - all eight taxonomy categories appear at least once (for count >= 8);
    - no two messages are byte-for-byte identical;
    - ticket IDs are unique and timestamps are valid ISO-8601 UTC.

    Raises RuntimeError if unique text cannot be produced after many attempts.
    """
    if count < len(CATEGORIES):
        raise ValueError(
            f"count={count} is too small to cover all {len(CATEGORIES)} categories"
        )
    rng = random.Random(seed)
    categories = _assign_categories(count, rng)
    used_messages = set()
    tickets: List[Ticket] = []
    base = datetime(2026, 1, 1, 9, 0, 0)

    for index, category in enumerate(categories):
        options = [p for p in _PAIN_POINTS if p[0] == category]
        _, _, subject, body = rng.choice(options)
        message = _render(body, rng)
        attempt = 0
        while message in used_messages and attempt < 200:
            _, _, subject, body = rng.choice(options)
            message = _render(body, rng)
            attempt += 1
        if message in used_messages:
            raise RuntimeError(
                f"could not produce unique message for ticket {index + 1}"
            )
        used_messages.add(message)

        created = base + timedelta(minutes=rng.randrange(0, 60 * 24 * 180))
        tickets.append(
            Ticket(
                ticket_id=f"T{index + 1:04d}",
                created_at=created.strftime(TIMESTAMP_FORMAT),
                subject=subject,
                message=message,
                channel=rng.choice(CHANNELS),
            )
        )
    return tickets


def write_tickets_csv(tickets: List[Ticket], path: str) -> None:
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=REQUIRED_COLUMNS)
        writer.writeheader()
        for t in tickets:
            writer.writerow(
                {
                    "ticket_id": t.ticket_id,
                    "created_at": t.created_at,
                    "subject": t.subject,
                    "message": t.message,
                    "channel": t.channel,
                }
            )


def write_labels_csv(rows: List[dict], path: str) -> None:
    fields = ["ticket_id", "category", "subcategory", "sentiment", "urgency"]
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row[field] for field in fields})


def generate_demo_dataset(
    count: int = DEMO_COUNT,
    seed: int = DEMO_SEED,
    path: str = DEMO_PATH,
) -> List[Ticket]:
    """Generate and write the synthetic demo dataset."""
    tickets = generate_tickets(count=count, seed=seed)
    write_tickets_csv(tickets, path)
    return tickets
