"""Tests for `--execute read` services selection."""

import unittest
from datetime import date, time, timedelta
from unittest import mock

from haunts import download, spreadsheet


def config(**options):
    def fake_get(name, default=None):
        return options.get(name, default)

    return fake_get


class TestGetReadServices(unittest.TestCase):
    def services(self, skip=(), **options):
        options.setdefault("USER_EMAIL", "me@bopen.eu")
        fake = config(**options)
        with mock.patch("haunts.download.get", fake), mock.patch("haunts.proton.get", fake):
            return download.get_read_services(skip=skip)

    def test_default_with_proton(self):
        self.assertEqual(self.services(PROTON_CLI="proton"), ["google", "proton"])

    def test_default_without_proton(self):
        self.assertEqual(self.services(), ["google"])

    def test_proton_only(self):
        self.assertEqual(
            self.services(READ_FROM_SERVICES="proton", PROTON_CLI="proton"), ["proton"]
        )

    def test_google_only(self):
        self.assertEqual(
            self.services(READ_FROM_SERVICES="google", PROTON_CLI="proton"), ["google"]
        )

    def test_spaces_and_case(self):
        self.assertEqual(
            self.services(READ_FROM_SERVICES=" Proton , GOOGLE ", PROTON_CLI="proton"),
            ["google", "proton"],
        )

    def test_explicit_proton_without_cli(self):
        with self.assertRaisesRegex(download.ConfigurationError, "PROTON_CLI"):
            self.services(READ_FROM_SERVICES="google,proton")

    def test_unknown_service(self):
        with self.assertRaisesRegex(download.ConfigurationError, "outlook"):
            self.services(READ_FROM_SERVICES="google,outlook")

    def test_skip(self):
        self.assertEqual(self.services(skip=["proton"], PROTON_CLI="proton"), ["google"])
        self.assertEqual(self.services(skip=["google"], PROTON_CLI="proton"), ["proton"])

    def test_skip_explicit_proton_without_cli(self):
        self.assertEqual(
            self.services(skip=["proton"], READ_FROM_SERVICES="google,proton"), ["google"]
        )

    def test_proton_without_email(self):
        with self.assertRaisesRegex(download.ConfigurationError, "PROTON_EMAIL"):
            self.services(PROTON_CLI="proton", USER_EMAIL="")

    def test_proton_email_only(self):
        self.assertEqual(
            self.services(
                READ_FROM_SERVICES="proton",
                PROTON_CLI="proton",
                USER_EMAIL="",
                PROTON_EMAIL="me@pm.me",
            ),
            ["proton"],
        )

    def test_skip_everything(self):
        with self.assertRaisesRegex(download.ConfigurationError, "No calendar service"):
            self.services(skip=["google", "proton"], PROTON_CLI="proton")


class TestFilterMyEvents(unittest.TestCase):
    def test_answers(self):
        def event(id, status):
            return {
                "id": id,
                "creator": {"email": "other@bopen.eu"},
                "attendees": [{"email": "me@bopen.eu", "responseStatus": status}],
            }

        events = [
            event("accepted", "accepted"),
            event("tentative", "tentative"),
            event("needsAction", "needsAction"),
            event("declined", "declined"),
            {"id": "mine", "creator": {"email": "me@bopen.eu"}},
            {"id": "not invited", "creator": {"email": "other@bopen.eu"}},
        ]
        with mock.patch("haunts.download.get", config(USER_EMAIL="me@bopen.eu")):
            self.assertEqual(
                [e["id"] for e in download.filter_my_events(events)],
                ["accepted", "tentative", "needsAction", "mine"],
            )


class TestDescribeTiming(unittest.TestCase):
    def test_timed(self):
        event = {"start": {"dateTime": "2026-11-10T10:30:00+01:00"}}
        for minutes, expected in (
            (60, "at 10:30:00 (lasts 1 hour)"),
            (90, "at 10:30:00 (lasts 1.5 hours)"),
            (120, "at 10:30:00 (lasts 2 hours)"),
            (20, "at 10:30:00 (lasts 0.33 hours)"),
        ):
            with self.subTest(minutes=minutes):
                self.assertEqual(
                    download.describe_timing(event, time(10, 30), timedelta(minutes=minutes)),
                    expected,
                )

    def test_full_day(self):
        event = {"start": {"date": "2026-11-10"}}
        self.assertEqual(download.describe_timing(event, time(0, 0), timedelta(days=1)), "full day")
        self.assertEqual(
            download.describe_timing(event, time(0, 0), timedelta(days=3)),
            "full day (3 days)",
        )


class TestExtractEvents(unittest.TestCase):
    def read(self, start="2025-03-11", event_ids={}, links={}):
        """Read events of 2025-03-11, when the sheet already has lines for given ids and links.

        Returns the dates of the added lines and the printed messages.
        """
        event = {
            "id": "ev1",
            "summary": "Meeting",
            "creator": {"email": "me@bopen.eu"},
            "start": {"date": start},
            "end": {"date": "2025-03-12"},
            "htmlLink": "https://calendar/ev1",
            "calendar_id": "me@bopen.eu",
        }
        sheet_values = {"Event id": event_ids, "Link": links}
        with mock.patch.multiple(
            "haunts.download",
            get=config(USER_EMAIL="me@bopen.eu"),
            get_credentials=mock.Mock(),
            build=mock.MagicMock(),
            get_calendars=lambda *args, **kwargs: {},
            get_calendars_names=lambda *args, **kwargs: {},
            get_events_at=lambda *args: [event],
            get_calendar_col_values=lambda sheet, month, col_name: sheet_values[col_name],
            append_line=mock.DEFAULT,
            click=mock.DEFAULT,
        ) as mocks:
            download.extract_events("config", "March", "2025-03-11")
        added = [call.kwargs["date_col"] for call in mocks["append_line"].call_args_list]
        output = "\n".join(call.args[0] for call in mocks["click"].echo.call_args_list)
        return added, output

    def test_new_event(self):
        added, output = self.read(event_ids={"ev2": {date(2025, 3, 11)}})
        self.assertEqual(added, [date(2025, 3, 11)])
        self.assertNotIn("already present", output)

    def test_already_present(self):
        for dates in ({date(2025, 3, 11)}, {date(2025, 3, 10), date(2025, 3, 11)}, {None}):
            for options in (
                {"event_ids": {"ev1": dates}},
                {"links": {"https://calendar/ev1": dates}},
            ):
                with self.subTest(**options):
                    added, output = self.read(**options)
                    self.assertEqual(added, [])
                    self.assertIn("already present in the sheet. Skipping…", output)

    def test_rescheduled(self):
        for options in (
            {"event_ids": {"ev1": {date(2025, 3, 10)}}},
            {"links": {"https://calendar/ev1": {date(2025, 3, 10)}}},
        ):
            with self.subTest(**options):
                added, output = self.read(**options)
                self.assertEqual(added, [date(2025, 3, 11)])
                self.assertIn("already present in the sheet at 2025-03-10.", output)

    def test_started_the_day_before(self):
        added, output = self.read(start="2025-03-10", event_ids={"ev1": {date(2025, 3, 10)}})
        self.assertEqual(added, [])
        self.assertIn("already present in the sheet. Skipping…", output)


class TestGetCalendarColValues(unittest.TestCase):
    def test_dates(self):
        sheet = mock.MagicMock()
        sheet.values().get().execute.side_effect = [
            {"values": [["Date", "Project", "Event id", "Link"]]},
            {
                "values": [
                    [45726, "Team", "ev1", "https://calendar/ev1"],
                    [45726, "Lunch"],
                    [],
                    [45727.5, "Team", "ev1"],
                    ["", "Team", "ev2"],
                    ["11/03/2025", "Team", "ev3"],
                ]
            },
        ]
        with mock.patch("haunts.spreadsheet.get", config(CONTROLLER_SHEET_DOCUMENT_ID="x")):
            self.assertEqual(
                spreadsheet.get_calendar_col_values(sheet, "March", "Event id"),
                {"ev1": {date(2025, 3, 10), date(2025, 3, 11)}, "ev2": {None}, "ev3": {None}},
            )


class TestGetCalendarsById(unittest.TestCase):
    def test_ids_and_read_from(self):
        sheet = mock.MagicMock()
        sheet.values().get().execute.return_value = {
            "values": [
                ["team@group", "Team"],
                ["accounting@group", "Customer meetings", "team@group"],
                ["accounting@group", "Customer meetings alias"],
                ["other@group", "Other", ""],
                ["proton@group", "Proton project", "proton:cal1"],
                ["incomplete"],
            ]
        }
        with mock.patch("haunts.spreadsheet.get", config(CONTROLLER_SHEET_DOCUMENT_ID="x")):
            self.assertEqual(
                spreadsheet.get_calendars_by_id(sheet),
                {
                    "team@group": "Customer meetings",
                    "accounting@group": "Customer meetings",
                    "other@group": "Other",
                    "proton@group": "Proton project",
                    "proton:cal1": "Proton project",
                },
            )


if __name__ == "__main__":
    unittest.main()
