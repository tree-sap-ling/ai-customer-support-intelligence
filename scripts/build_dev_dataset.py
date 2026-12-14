#!/usr/bin/env python3
"""Build the development evaluation dataset (Sprint 3.2).

Writes two files:
- evals/dev_tickets.csv  (ticket input columns only)
- evals/dev_labels.csv   (draft expected classifications)

The 30 scenarios below are independently authored for this dataset. They do
not reuse the demo generator, its pain-point templates, or its opener/closer
combinations. Expected labels are draft annotations pending Product Owner
review and are never written into the ticket input file.

Standard library only.
"""

from __future__ import annotations

import csv
import os

TICKET_FIELDS = ["ticket_id", "created_at", "subject", "message", "channel"]
LABEL_FIELDS = ["ticket_id", "category", "subcategory", "sentiment", "urgency"]

# (ticket_id, created_at, subject, message, channel,
#  category, subcategory, sentiment, urgency)
ROWS = [
    (
        "D0001", "2026-03-02T09:15:00Z", "Locked out of my account since this morning",
        "Hi, I've been unable to sign in since about 9am. My password is correct, but the login form keeps returning a generic failure. This is stopping me from preparing a client deliverable that is due today. Could you please reset whatever needs resetting? Kind regards, Marta",
        "email", "Authentication", "AUTH-LOGIN", "Neutral", "High",
    ),
    (
        "D0002", "2026-03-02T11:42:00Z", "Whole office locked out by SSO failure",
        "This is the third time this month. Our Okta SSO is down again and nobody at Globex can get into the product. We have 40 people sitting idle. I want this fixed immediately and I want to know what you are doing to stop it happening again.",
        "phone", "Authentication", "AUTH-SSO", "Negative", "Critical",
    ),
    (
        "D0003", "2026-03-03T14:05:00Z", "Keeps signing me out",
        "its so annoying, i get signed out every few minutes and have to log back in. lost work twice today. can you fix? im on chrome if that matters",
        "chat", "Authentication", "AUTH-SESSION", "Negative", "High",
    ),
    (
        "D0004", "2026-03-04T08:30:00Z", "Two-factor codes not accepted",
        "Hello, thank you for the help so far. Our team's authenticator codes are consistently rejected, and as a result three colleagues cannot reach their dashboards this morning. We would be grateful for a quick look when someone is available. Best, Priya",
        "email", "Authentication", "AUTH-2FA", "Neutral", "High",
    ),
    (
        "D0005", "2026-03-05T10:10:00Z", "Invoice shows the wrong amount",
        "The March invoice lists a total that does not match the agreed quote. The difference is small but our finance team cannot reconcile it. Please advise what the correct figure should be.",
        "web_form", "Billing", "BILL-INVOICE", "Neutral", "Medium",
    ),
    (
        "D0006", "2026-03-06T16:20:00Z", "Refund still not received",
        "seriously? i requested a refund 4 weeks ago and still nothing. this is not a huge amount but its the principle. when will it be processed",
        "email", "Billing", "BILL-REFUND", "Negative", "Medium",
    ),
    (
        "D0007", "2026-03-09T09:00:00Z", "Payment failing and service now suspended",
        "Our card was charged successfully but the payment was not registered, and the account has now been suspended. All 12 users are affected. This is urgent, please restore access as soon as possible.",
        "phone", "Billing", "BILL-PAYMENT", "Neutral", "Critical",
    ),
    (
        "D0008", "2026-03-10T13:45:00Z", "How to add more seats",
        "Hi there, we are growing and would like to add five seats to our current plan. Could you point us to the right screen? Thanks a lot.",
        "web_form", "Billing", "BILL-PLAN", "Neutral", "Low",
    ),
    (
        "D0009", "2026-03-11T15:25:00Z", "Dashboard is slow to load",
        "Lately the dashboard takes roughly half a minute to become usable. It is still functional, just slow. We are on the latest version. Any idea what might cause this?",
        "chat", "Performance", "PERF-SLOW", "Neutral", "Medium",
    ),
    (
        "D0010", "2026-03-12T08:05:00Z", "Service down since this morning",
        "THIS IS UNACCEPTABLE. the service has been down since 8am and there is no update anywhere. we cant work at all. fix it now.",
        "email", "Performance", "PERF-OUTAGE", "Negative", "Critical",
    ),
    (
        "D0011", "2026-03-13T12:00:00Z", "Monthly report generation times out",
        "When I run the monthly revenue report it times out after about two minutes and the browser shows an error. Exporting the same period also fails. We need this report for the board meeting on Friday.",
        "email", "Performance", "PERF-TIMEOUT", "Neutral", "High",
    ),
    (
        "D0012", "2026-03-16T17:35:00Z", "Dashboard figures seem out of date",
        "The numbers on our overview screen look a few hours behind the raw tables. I am not sure whether this is expected behaviour or a fault. Can you clarify?",
        "web_form", "Performance", "PERF-LAG", "Neutral", "Medium",
    ),
    (
        "D0013", "2026-03-17T09:50:00Z", "API returning 401 despite valid key",
        "Our integration started failing with 401 responses yesterday. The key has not changed and is still listed as active. This blocks our nightly data sync.",
        "chat", "Integrations", "INT-API", "Neutral", "High",
    ),
    (
        "D0014", "2026-03-18T14:15:00Z", "Salesforce records not updating",
        "our salesforce sync hasnt run since tuesday. its not the end of the world because we can export manually, but its extra work every day. can you take a look?",
        "email", "Integrations", "INT-SYNC", "Neutral", "Medium",
    ),
    (
        "D0015", "2026-03-19T10:40:00Z", "Webhooks no longer being delivered",
        "Outbound webhooks to our payment processor stopped on Monday. Customer renewals are not being recorded on our side, which affects real revenue. Please treat this as a priority.",
        "email", "Integrations", "INT-WEBHOOK", "Neutral", "High",
    ),
    (
        "D0016", "2026-03-20T11:20:00Z", "Import keeps failing",
        "Hi, hope your week is going well. When I try to import a small CSV of contacts the import stops partway and shows a mapping error. It is not urgent, but any tips would be appreciated. Thanks.",
        "chat", "Integrations", "INT-EXPORT", "Neutral", "Low",
    ),
    (
        "D0017", "2026-03-23T09:30:00Z", "Cannot create new orders",
        "The 'New order' action appears to do nothing. Our sales team cannot register any new business since this started. We are losing deals every hour.",
        "phone", "Product Functionality", "FUNC-CREATE", "Neutral", "Critical",
    ),
    (
        "D0018", "2026-03-24T16:05:00Z", "Edits disappear",
        "why do my edits keep vanishing?? i update a record, it looks saved, then a minute later its back to the old value. so frustrating.",
        "chat", "Product Functionality", "FUNC-EDIT", "Negative", "High",
    ),
    (
        "D0019", "2026-03-25T10:00:00Z", "Unable to remove old projects",
        "Hello, we would like to clean up a number of archived projects but the delete option seems unavailable for them. Nothing urgent, but it would help keep the workspace tidy. Many thanks.",
        "email", "Product Functionality", "FUNC-DELETE", "Neutral", "Low",
    ),
    (
        "D0020", "2026-03-26T13:10:00Z", "Search and filters are unreliable",
        "Two problems: searching by client name often returns unrelated records, and the date filter resets after every search. We can work around it by scrolling, but it slows the team down.",
        "web_form", "Product Functionality", "FUNC-SEARCH", "Neutral", "Medium",
    ),
    (
        "D0021", "2026-03-27T15:45:00Z", "Report numbers do not match",
        "The quarterly report total is completely different from what the dashboard shows for the same period. This is going to leadership, so we need to know which number is right and why they diverge.",
        "email", "Product Functionality", "FUNC-REPORT", "Neutral", "High",
    ),
    (
        "D0022", "2026-03-30T09:20:00Z", "Where did the export button go",
        "Hi, I cannot find the export button any more. Has it moved? A pointer would be great, thanks.",
        "chat", "Usability", "UX-NAVIGATION", "Neutral", "Low",
    ),
    (
        "D0023", "2026-03-31T14:40:00Z", "New starters cannot get set up",
        "Our new hires are really struggling with the initial setup. The wizard is confusing and two of them gave up. This is slowing our onboarding and it is becoming a recurring complaint.",
        "email", "Usability", "UX-ONBOARDING", "Negative", "Medium",
    ),
    (
        "D0024", "2026-04-01T10:30:00Z", "Screen reader cannot navigate main menu",
        "I rely on a screen reader, and the main navigation is not announced correctly, which makes the product unusable for me. Could you look into this? I am happy to provide details.",
        "web_form", "Usability", "UX-ACCESSIBILITY", "Neutral", "High",
    ),
    (
        "D0025", "2026-04-02T18:00:00Z", "Error message is useless",
        "it just says 'operation failed' with no reason. how am i supposed to know what went wrong?? pretty annoying for something that takes 2 seconds",
        "chat", "Usability", "UX-CONFUSING", "Negative", "Low",
    ),
    (
        "D0026", "2026-04-03T08:15:00Z", "Date format follows US style",
        "Our team is in the UK and all dates are shown as MM/DD/YYYY. Is it possible to switch to DD/MM/YYYY? It causes real confusion when we plan around deadlines.",
        "email", "Usability", "UX-LANGUAGE", "Neutral", "Medium",
    ),
    (
        "D0027", "2026-04-06T11:55:00Z", "Would love a mobile app",
        "Hello, the product is great. It would make a big difference to approve requests from a phone when I am travelling. Just a thought for the roadmap, thanks for listening.",
        "web_form", "Feature Request", "FR-NEW", "Positive", "Low",
    ),
    (
        "D0028", "2026-04-07T13:35:00Z", "Bulk editing would save time",
        "At the moment we have to edit records one by one, which takes a long time for large batches. Bulk editing would be a welcome improvement.",
        "email", "Feature Request", "FR-ENHANCE", "Neutral", "Low",
    ),
    (
        "D0029", "2026-04-08T15:10:00Z", "Slack notifications would help",
        "Hi, a native Slack integration for task notifications would be brilliant for our team. We currently rely on email and things get missed.",
        "chat", "Feature Request", "FR-INTEGRATION", "Neutral", "Low",
    ),
    (
        "D0030", "2026-04-09T12:25:00Z", "Great new reporting view",
        "Just wanted to say the new reporting view is excellent. Our weekly review is noticeably faster and the team is genuinely pleased. Well done.",
        "phone", "Other", "OTHER-COMPLIMENT", "Positive", "Low",
    ),
]


def main() -> int:
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    tickets_path = os.path.join(root, "evals", "dev_tickets.csv")
    labels_path = os.path.join(root, "evals", "dev_labels.csv")

    with open(tickets_path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=TICKET_FIELDS)
        writer.writeheader()
        for row in ROWS:
            writer.writerow(dict(zip(TICKET_FIELDS, row[:5])))

    with open(labels_path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=LABEL_FIELDS)
        writer.writeheader()
        for row in ROWS:
            writer.writerow(
                {
                    "ticket_id": row[0],
                    "category": row[5],
                    "subcategory": row[6],
                    "sentiment": row[7],
                    "urgency": row[8],
                }
            )

    print(f"wrote {len(ROWS)} tickets -> {tickets_path}")
    print(f"wrote {len(ROWS)} labels  -> {labels_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
