"""Monthly sheet validation using the shape of Sheets API responses."""

import unittest
from unittest import mock

import click

from haunts import ini, report, spreadsheet


class TestSheetHeaders(unittest.TestCase):
    def setUp(self):
        self.config = {"CONTROLLER_SHEET_DOCUMENT_ID": "example"}
        patch = mock.patch.object(ini, "parser", {"haunts": self.config})
        patch.start()
        self.addCleanup(patch.stop)
        self.sheet = mock.MagicMock()
        self.fetch = self.sheet.values().get().execute
        self.columns = ["Date", "Project", "Activity", "Details", "Spent", "Action"]

    def test_no_header_row(self):
        for response in ({}, {"values": []}, {"values": [[]]}, {"values": [["", " "]]}):
            with self.subTest(response=response):
                self.fetch.return_value = response
                with self.assertRaisesRegex(click.ClickException, "Apr.*header.*row 1"):
                    spreadsheet.get_headers(self.sheet, "Apr")

    @mock.patch("haunts.spreadsheet.create_event")
    def test_sync_checks_all_output_columns_before_creating_an_event(self, create_event):
        self.config["LINK_COLUMN_NAME"] = "URL"
        self.fetch.return_value = {"values": [self.columns]}
        data = {"values": [[45000, "work", "Meeting", "", 1, ""]]}
        with self.assertRaisesRegex(click.ClickException, "Apr.*Event id.*URL"):
            spreadsheet.sync_events(None, self.sheet, data, {"work": "id"}, [], "Apr")
        create_event.assert_not_called()
        self.sheet.values().batchUpdate.assert_not_called()

    @mock.patch("haunts.spreadsheet.delete_event")
    def test_sync_checks_headers_before_deleting_an_event(self, delete_event):
        self.fetch.return_value = {"values": [self.columns + ["Event id"]]}
        data = {"values": [[45000, "work", "Meeting", "", 1, "D", "id"]]}
        with self.assertRaisesRegex(click.ClickException, "Apr.*Link"):
            spreadsheet.sync_events(None, self.sheet, data, {"work": "id"}, [], "Apr")
        delete_event.assert_not_called()
        self.sheet.values().batchClear.assert_not_called()

    @mock.patch("haunts.spreadsheet.create_event")
    def test_sync_accepts_reordered_custom_headers_without_start_time(self, create_event):
        self.config["DATE_COLUMN_NAME"] = "Day"
        headers = ["Link", "Event id", "Day", *self.columns[1:], "Extra"]
        self.fetch.return_value = {"values": [headers]}
        create_event.return_value = {"next_slot": None, "id": "new", "link": "url"}
        data = {"values": [["", "", 45000, "work", "Meeting", "", 1, ""]]}
        spreadsheet.sync_events(None, self.sheet, data, {"work": "id"}, [], "Apr")
        self.fetch.assert_called_once()
        create_event.assert_called_once()
        updates = self.sheet.values().batchUpdate.call_args.kwargs["body"]["data"]
        self.assertEqual([u["range"] for u in updates], ["Apr!H2", "Apr!B2", "Apr!A2"])

    def test_sync_accepts_a_header_only_sheet(self):
        self.fetch.return_value = {"values": [self.columns + ["Event id", "Link"]]}
        spreadsheet.sync_events(None, self.sheet, {}, {}, [], "Apr")
        self.sheet.values().batchUpdate.assert_not_called()

    def test_report_only_requires_the_columns_it_uses(self):
        self.config["ACTION_COLUMN_NAME"] = "Status"
        self.config["ACTIVITY_COLUMN_NAME"] = "Summary"
        self.fetch.return_value = {"values": [["Date", "Project", "Spent", "Status"]]}
        self.assertEqual(report.create_report(self.sheet, "Apr", {}), {})
        with self.assertRaisesRegex(click.ClickException, "Apr.*Summary"):
            report.create_report(self.sheet, "Apr", {}, filter="Meeting")

    def test_read_checks_the_configured_event_column(self):
        self.config["EVENT_ID_COLUMN_NAME"] = "Calendar id"
        self.fetch.return_value = {"values": [self.columns]}
        with self.assertRaisesRegex(click.ClickException, "Apr.*Calendar id"):
            spreadsheet.get_calendar_col_values(self.sheet, "Apr", "Event id")

    def test_read_uses_the_configured_header_beyond_z(self):
        self.config["EVENT_ID_COLUMN_NAME"] = "Calendar id"
        headers = [str(i) for i in range(26)] + ["Calendar id"]
        self.fetch.side_effect = [{"values": [headers]}, {"values": [["one"], [], ["two"]]}]
        values = spreadsheet.get_calendar_col_values(self.sheet, "Apr", "Event id")
        self.assertEqual(values, ["one", "two"])
        self.sheet.values().get.assert_called_with(spreadsheetId="example", range="Apr!AA2:AA")
