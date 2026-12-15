"""Offline unit tests for ticket CSV ingestion and validation.

Fixtures are created inside the tests with tempfile; no holdout or reference
data is used. Standard library only.
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest

SRC_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

import data  # noqa: E402

HEADER = "ticket_id,created_at,subject,message,channel"
VALID_ROW = "T0001,2026-01-15T09:30:00Z,Login fails,User cannot log in,email"

VALID_TICKET = data.Ticket(
    ticket_id="T0001",
    created_at="2026-01-15T09:30:00Z",
    subject="Login fails",
    message="User cannot log in",
    channel="email",
)


class IngestionTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "tickets.csv")

    def write(self, text, encoding="utf-8", newline=""):
        with open(self.path, "w", encoding=encoding, newline=newline) as handle:
            handle.write(text)

    def write_bytes(self, payload: bytes):
        with open(self.path, "wb") as handle:
            handle.write(payload)

    def expect_error(self, fragment: str):
        with self.assertRaises(data.DataValidationError) as ctx:
            data.read_tickets(self.path)
        self.assertIn(fragment, str(ctx.exception))
        return str(ctx.exception)


class ValidInputTests(IngestionTestCase):
    def test_valid_csv_loads(self):
        self.write(f"{HEADER}\n{VALID_ROW}\n")
        tickets = data.read_tickets(self.path)
        self.assertEqual(len(tickets), 1)
        self.assertEqual(tickets[0], VALID_TICKET)

    def test_multiple_rows_keep_order(self):
        self.write(
            f"{HEADER}\n"
            "T0001,2026-01-15T09:30:00Z,A,First message,email\n"
            "T0002,2026-01-16T10:00:00Z,B,Second message,chat\n"
        )
        tickets = data.read_tickets(self.path)
        self.assertEqual([t.ticket_id for t in tickets], ["T0001", "T0002"])

    def test_extra_columns_are_ignored(self):
        self.write(
            "ticket_id,created_at,subject,message,channel,extra_note\n"
            "T0001,2026-01-15T09:30:00Z,Login fails,User cannot log in,email,ignored\n"
        )
        tickets = data.read_tickets(self.path)
        self.assertEqual(len(tickets), 1)
        self.assertEqual(tickets[0].ticket_id, "T0001")

    def test_utf8_bom_is_accepted(self):
        self.write_bytes(b"\xef\xbb\xbf" + f"{HEADER}\n{VALID_ROW}\n".encode("utf-8"))
        tickets = data.read_tickets(self.path)
        self.assertEqual(len(tickets), 1)
        self.assertEqual(tickets[0].ticket_id, "T0001")

    def test_fields_are_stripped(self):
        self.write(
            "ticket_id,created_at,subject,message,channel\n"
            " T0001 , 2026-01-15T09:30:00Z , Login fails , User cannot log in , email \n"
        )
        tickets = data.read_tickets(self.path)
        self.assertEqual(tickets[0], VALID_TICKET)

    def test_quoted_fields_with_commas_and_newlines(self):
        self.write(
            "ticket_id,created_at,subject,message,channel\n"
            'T0001,2026-01-15T09:30:00Z,"Subject, with comma","Line one\nLine two",chat\n'
        )
        tickets = data.read_tickets(self.path)
        self.assertEqual(tickets[0].subject, "Subject, with comma")
        self.assertEqual(tickets[0].message, "Line one\nLine two")


class MissingFileAndHeaderTests(IngestionTestCase):
    def test_missing_file(self):
        with self.assertRaises(data.DataValidationError) as ctx:
            data.read_tickets(os.path.join(self.tmp.name, "absent.csv"))
        self.assertIn("file not found", str(ctx.exception))

    def test_empty_file(self):
        self.write("")
        self.expect_error("file is empty")

    def test_header_only_file(self):
        self.write(f"{HEADER}\n")
        self.expect_error("header but no ticket rows")

    def test_missing_required_column(self):
        self.write("ticket_id,created_at,subject,channel\n")
        self.expect_error("missing required columns: message")

    def test_duplicate_headers(self):
        self.write("ticket_id,created_at,subject,message,channel,channel\n")
        self.expect_error("duplicate column names: channel")


class RecordValidationTests(IngestionTestCase):
    def test_malformed_csv_record(self):
        self.write(f"{HEADER}\nT0001,2026-01-15T09:30:00Z,\"unterminated,email\n")
        message = self.expect_error("malformed CSV record")
        self.assertIn("line 2", message)

    def test_wrong_field_count(self):
        self.write(f"{HEADER}\nT0001,2026-01-15T09:30:00Z,Login,message,email,extra\n")
        self.expect_error("row 2: expected 5 fields, found 6")

    def test_duplicate_ticket_ids(self):
        self.write(
            f"{HEADER}\n{VALID_ROW}\n"
            'T0001,2026-01-15T09:30:00Z,"Other, subject","Other text",chat\n'
        )
        message = self.expect_error("row 3: duplicate ticket_id 'T0001'")
        self.assertIn("row 3", message)

    def test_invalid_record_after_valid_multiline_record(self):
        """Row numbers must count physical lines, including multiline fields."""
        self.write(
            f"{HEADER}\n"
            'T0001,2026-01-15T09:30:00Z,"Subject, with comma","Line one\nLine two",chat\n'
            "T0002,2026-01-16T10:00:00Z,Broken,message,email,extra\n"
        )
        message = self.expect_error("row 4: expected 5 fields, found 6")
        self.assertIn("row 4", message)

    def test_empty_ticket_id(self):
        self.write(f"{HEADER}\n,2026-01-15T09:30:00Z,Subject,Message,email\n")
        self.expect_error("row 2: field 'ticket_id' must not be empty")

    def test_invalid_calendar_date(self):
        self.write(f"{HEADER}\nT0001,2026-02-30T09:30:00Z,Subject,Message,email\n")
        self.expect_error("row 2: field 'created_at' is not a valid calendar date")

    def test_invalid_timestamp_format(self):
        self.write(f"{HEADER}\nT0001,2026-01-15 09:30:00,Subject,Message,email\n")
        self.expect_error("row 2: field 'created_at' has an invalid timestamp format")

    def test_invalid_channel(self):
        self.write(f"{HEADER}\nT0001,2026-01-15T09:30:00Z,Subject,Message,mail\n")
        self.expect_error("row 2: field 'channel' has an unsupported value 'mail'")

    def test_whitespace_only_fields(self):
        self.write(f"{HEADER}\nT0001,   ,Subject,Message,email\n")
        self.expect_error("row 2: field 'created_at' must not be empty")

    def test_whitespace_only_message(self):
        self.write(f"{HEADER}\nT0001,2026-01-15T09:30:00Z,Subject,   ,email\n")
        self.expect_error("row 2: field 'message' must not be empty")

    def test_invalid_utf8(self):
        self.write_bytes(f"{HEADER}\n".encode("utf-8") + b"T0001,2026-01-15T09:30:00Z,S,Message \xff,email\n")
        self.expect_error("not valid UTF-8")


class HelperFunctionTests(unittest.TestCase):
    def test_validate_timestamp_accepts_exact_format(self):
        self.assertTrue(data.validate_timestamp("2026-01-15T09:30:00Z"))

    def test_validate_timestamp_rejects_offsets_and_spaces(self):
        self.assertFalse(data.validate_timestamp("2026-01-15T09:30:00+00:00"))
        self.assertFalse(data.validate_timestamp("2026-01-15 09:30:00"))
        self.assertFalse(data.validate_timestamp("2026-02-30T09:30:00Z"))

    def test_validate_channel(self):
        self.assertTrue(data.validate_channel("web_form"))
        self.assertFalse(data.validate_channel("sms"))


class DemoDatasetTests(unittest.TestCase):
    def test_demo_dataset_loads_with_200_tickets(self):
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        path = os.path.join(project_root, "data", "demo_tickets.csv")
        if not os.path.exists(path):
            self.fail("demo dataset not present")
        tickets = data.read_tickets(path)
        self.assertEqual(len(tickets), 200)
        self.assertEqual(len({t.ticket_id for t in tickets}), 200)


if __name__ == "__main__":
    unittest.main()
