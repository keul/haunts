import datetime
import string
import sys
import time
import click
from colorama import Back, Fore, Style
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from . import LOGGER
from . import actions
from .credentials import get_credentials
from .calendars import ORIGIN_TIME, create_event, delete_event
from .ini import get

# If scopes are modified, delete the sheets-token file
SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]


def get_col(row, index, default=None):
    try:
        return row[index]
    except IndexError:
        return default


def column_name(default):
    """Return the configured title for a monthly sheet column."""
    return get(default.upper().replace(" ", "_") + "_COLUMN_NAME", default)


def column_letters(index):
    """Convert a zero-based index in the A:ZZ range to its Sheets column name."""
    prefix, letter = divmod(index, 26)
    return (string.ascii_uppercase[prefix - 1] if prefix else "") + string.ascii_uppercase[letter]


def get_headers(sheet, month, indexes=False, required=()):
    """Check the headers needed by this operation and return their column positions."""
    selected_month = (
        sheet.values()
        .get(spreadsheetId=get("CONTROLLER_SHEET_DOCUMENT_ID"), range=f"{month}!A1:ZZ1")
        .execute()
    )
    rows = selected_month.get("values", [])
    if not rows or not any(str(cell).strip() for cell in rows[0]):
        raise click.ClickException(f'Sheet "{month}" has no column headers in row 1.')

    values = rows[0]
    names = [column_name(name) for name in required]
    missing = [name for name in names if name not in values]
    if missing:
        raise click.ClickException(
            f'Sheet "{month}" is missing columns in row 1: {", ".join(missing)}. '
            "Check the headers and column names in haunts.ini."
        )
    if indexes:
        return {k: values.index(k) for k in values}
    return {k: column_letters(values.index(k)) for k in values}


def sync_events(config_dir, sheet, data, calendars, days, month, projects=[], allowed_actions=[]):
    """Create an event when action column is empty."""
    # Validate the output columns before creating or deleting any calendar events.
    required = ("Date", "Project", "Activity", "Details", "Spent", "Action", "Event id", "Link")
    headers_id = get_headers(sheet, month, indexes=True, required=required)
    headers = {name: column_letters(index) for name, index in headers_id.items()}
    last_to_time = None
    last_date = None
    warn_lines = []

    for y, row in enumerate(data.get("values", [])):
        action = ""
        try:
            action = row[headers_id[get("ACTION_COLUMN_NAME", "Action")]]
        except IndexError:
            # We have no action defined
            pass

        project = get_col(row, headers_id[get("PROJECT_COLUMN_NAME", "Project")])

        if action == actions.IGNORE or action == actions.IGNORE_ALL:
            continue

        if (
            # We want to filter by Action value and current action is not in the provided set
            (allowed_actions and action not in allowed_actions and "empty" not in allowed_actions)
            or
            # …or action is not empty and we want to act on empty Action lines only
            (action and "empty" in allowed_actions)
        ):
            LOGGER.debug(
                f"Action {action} at line {y + 1}, not in allowed actions {allowed_actions}"
            )
            continue

        current_date = get_col(row, headers_id[column_name("Date")])
        if not current_date:
            LOGGER.debug(f"No date found at line {y + 1}, skipping")
            continue

        if projects and project not in projects:
            continue

        date = ORIGIN_TIME + datetime.timedelta(days=current_date)
        default_start_time = (
            get_col(row, headers_id[get("START_TIME_COLUMN_NAME", "Start time")])
            if headers_id.get(get("START_TIME_COLUMN_NAME", "Start time"))
            and get_col(row, headers_id[get("START_TIME_COLUMN_NAME", "Start time")])
            else None
        )

        # In case we changed day, let's restart from START_TIME
        if current_date != last_date:
            last_to_time = None
        last_date = current_date

        # short circuit for date filters
        skip = len(days) > 0
        for d in days:
            if date.date() == d.date():
                skip = False
                break
        if skip:
            continue

        calendar = None

        try:
            calendar = calendars[project]
        except KeyError:
            click.echo(
                Back.YELLOW
                + Fore.BLACK
                + (
                    f"Cannot find a calendar id associated to project "
                    f'"{project}" at line {y + 2}'
                )
                + Style.RESET_ALL
            )
            warn_lines.append(y)
            continue

        if action == actions.DELETE:
            delete_event(
                config_dir=config_dir,
                calendar=calendar,
                event_id=get_col(row, headers_id[get("EVENT_ID_COLUMN_NAME", "Event id")]),
            )
            click.echo(
                f"Deleted event "
                f'"{get_col(row, headers_id[get("ACTIVITY_COLUMN_NAME", "Activity")])}" in date '
                f"{date.strftime('%d/%m')} from calendar {project}"
            )
            request = sheet.values().batchClear(
                spreadsheetId=get("CONTROLLER_SHEET_DOCUMENT_ID"),
                body={
                    "ranges": [
                        f"{month}!{headers[get('EVENT_ID_COLUMN_NAME', 'Event id')]}{y + 2}",
                        f"{month}!{headers[get('LINK_COLUMN_NAME', 'Link')]}{y + 2}",
                        f"{month}!{headers[get('ACTION_COLUMN_NAME', 'Action')]}{y + 2}",
                    ],
                },
            )

            try:
                request.execute()
            except HttpError as err:
                if err.status_code == 429:
                    click.echo("Too many requests")
                    click.echo(err.error_details)
                    click.echo("haunts will now pause for a while ⏲…")
                    time.sleep(60)
                    click.echo("Retrying…")
                    request.execute()
                else:
                    raise

            continue

        if action:
            # There's something in the action cell, but not recognized
            click.echo(
                Back.YELLOW
                + Fore.BLACK
                + f'Unknown action "{action}" at line {y + 2}. Ignoring…'
                + Style.RESET_ALL
            )
            warn_lines.append(y)
            continue

        event = create_event(
            config_dir=config_dir,
            calendar=calendar,
            date=date,
            summary=get_col(row, headers_id[get("ACTIVITY_COLUMN_NAME", "Activity")]),
            details=get_col(row, headers_id[get("DETAILS_COLUMN_NAME", "Details")]),
            length=get_col(row, headers_id[get("SPENT_COLUMN_NAME", "Spent")]),
            from_time=default_start_time or last_to_time,
        )
        last_to_time = event["next_slot"]

        request = sheet.values().batchUpdate(
            spreadsheetId=get("CONTROLLER_SHEET_DOCUMENT_ID"),
            body={
                "valueInputOption": "USER_ENTERED",
                "data": [
                    # Put the action to actions.IGNORE, in this way it will not be processed again
                    {
                        "range": f"{month}!{headers[get('ACTION_COLUMN_NAME', 'Action')]}{y + 2}",
                        "values": [[actions.IGNORE]],
                    },
                    # Save the event id, required to interact with the event in future
                    {
                        "range": (
                            f"{month}!{headers[get('EVENT_ID_COLUMN_NAME', 'Event id')]}{y + 2}"
                        ),
                        "values": [[event["id"]]],
                    },
                    # Quick link to the event on the calendar
                    {
                        "range": f"{month}!{headers[get('LINK_COLUMN_NAME', 'Link')]}{y + 2}",
                        "values": [[f'=HYPERLINK("{event["link"]}";"open")']],
                    },
                ],
            },
        )

        try:
            request.execute()
        except HttpError as err:
            if err.status_code == 429:
                click.echo("Too many requests")
                click.echo(err.error_details)
                click.echo("haunts will now pause for a while ⏲…")
                time.sleep(60)
                click.echo("Retrying…")
                request.execute()
            else:
                raise
    click.echo("Done!")

    if warn_lines:
        click.echo("")
        click.echo(
            Back.YELLOW
            + Fore.BLACK
            + (
                f"⚠️ ⚠️ ⚠️ - There are {len(warn_lines)} lines with warnings. "
                "Please check them. ⚠️ ⚠️ ⚠️ "
            )
            + Style.RESET_ALL
        )


def get_calendars(sheet, ignore_alias=False, use_read_col=False):
    """In case ignore_alias is true, only the first occurence of a calendar is returned.

    In case use_read_col is True, the preferred calendar id is taken from "read_from" column
    """
    RANGE = f"{get('CONTROLLER_SHEET_NAME', 'config')}!A2:C"
    calendars = (
        sheet.values().get(spreadsheetId=get("CONTROLLER_SHEET_DOCUMENT_ID"), range=RANGE).execute()
    )
    values = calendars.get("values", [])
    configured_calendars = {}
    for cols in values:
        if not use_read_col:
            try:
                id, alias = cols
            except ValueError:
                # not required alias column
                id, alias, _ = cols
            read_from = None
        else:
            try:
                id, alias, read_from = cols
            except ValueError:
                # no linked_id
                id, alias = cols
                read_from = None
        if ignore_alias and (id in configured_calendars or read_from in configured_calendars):
            continue
        configured_calendars[alias] = read_from or id
    return configured_calendars


def get_calendar_col_values(sheet, month, col_name):
    """Get all events ids for a month."""
    headers = get_headers(sheet, month, required=(col_name,))
    col_of_interest = headers[column_name(col_name)]
    RANGE = f"{month}!{col_of_interest}2:{col_of_interest}"
    events = (
        sheet.values().get(spreadsheetId=get("CONTROLLER_SHEET_DOCUMENT_ID"), range=RANGE).execute()
    )
    values = events.get("values", [])
    return [e[0] for e in values if e]


def get_calendars_names(sheet, flat=True):
    """Get all calendars names, giving precedence to alias defined in column "linked_calendar".

    If multiple aliases are found, the first one will be used
    """
    RANGE = f"{get('CONTROLLER_SHEET_NAME', 'config')}!A2:C"
    calendars = (
        sheet.values().get(spreadsheetId=get("CONTROLLER_SHEET_DOCUMENT_ID"), range=RANGE).execute()
    )
    values = calendars.get("values", [])
    names = {}
    for cols in values:
        try:
            id, alias, linked_id = cols
        except ValueError:
            # no linked_id
            id, alias = cols
            linked_id = None
        if names.get(linked_id) or (names.get(id) and not linked_id):
            continue
        names[linked_id or id] = alias if flat else {"alias": alias, "is_linked": bool(linked_id)}
    return names


def get_calendars_by_id(sheet):
    """Map every Google calendar id in the config sheet ("id" and "read_from" columns) to a
    project name.

    Calendars in "read_from" column take precedence, then the first occurence wins.
    """
    RANGE = f"{get('CONTROLLER_SHEET_NAME', 'config')}!A2:C"
    calendars = (
        sheet.values().get(spreadsheetId=get("CONTROLLER_SHEET_DOCUMENT_ID"), range=RANGE).execute()
    )
    read_from_ids = {}
    ids = {}
    for cols in calendars.get("values", []):
        if len(cols) < 2:
            continue
        id, alias = cols[0], cols[1]
        read_from = cols[2] if len(cols) > 2 else None
        if id:
            ids.setdefault(id, alias)
        if read_from:
            read_from_ids.setdefault(read_from, alias)
    return {**ids, **read_from_ids}


def get_first_empty_line(sheet, month):
    """Get the first empty line in a month."""
    RANGE = f"{month}!A1:A"
    lines = (
        sheet.values().get(spreadsheetId=get("CONTROLLER_SHEET_DOCUMENT_ID"), range=RANGE).execute()
    )
    values = lines.get("values", [])
    return len(values) + 1


def format_duration(duration):
    """Given a timedelta duration, format is as a string.

    String format will be H,X or H if minutes are 0.
    X is the decimal part of the hour (30 minutes are 0.5 hours, etc)
    """
    hours = duration.total_seconds() / 3600
    if hours % 1 == 0:
        return str(int(hours))
    return str(hours).replace(".", ",")


def append_line(
    sheet,
    month,
    date_col,
    time_col,
    project_col,
    activity_col,
    event_id_col=None,
    link_col="",
    details_col="",
    action_col="",
    duration_col=None,
):
    """Append a new line at the end of a sheet."""
    next_av_line = get_first_empty_line(sheet, month)
    headers_id = get_headers(sheet, month, indexes=True)
    # Now write a new line at position next_av_line
    range = f"{month}!A{next_av_line}:ZZ{next_av_line}"
    values_line = []
    formatted_time_col = time_col.strftime("%H:%M") if time_col else ""
    formatted_duration_col = format_duration(duration_col) if duration_col else ""
    full_day = formatted_time_col == "00:00" and formatted_duration_col == "24"
    for key, index in headers_id.items():
        if key == column_name("Date"):
            values_line.append(date_col.strftime("%d/%m/%Y"))
        elif key == get("START_TIME_COLUMN_NAME", "Start time"):
            values_line.append(formatted_time_col if not full_day else "")
        elif key == get("PROJECT_COLUMN_NAME", "Project"):
            values_line.append(project_col)
        elif key == get("ACTIVITY_COLUMN_NAME", "Activity"):
            values_line.append(activity_col)
        elif key == get("DETAILS_COLUMN_NAME", "Details"):
            values_line.append(details_col)
        elif key == get("EVENT_ID_COLUMN_NAME", "Event id"):
            values_line.append(event_id_col)
        elif key == get("LINK_COLUMN_NAME", "Link"):
            values_line.append(link_col)
        elif key == get("ACTION_COLUMN_NAME", "Action"):
            values_line.append(action_col)
        elif key == get("SPENT_COLUMN_NAME", "Spent"):
            values_line.append(formatted_duration_col if not full_day else "")
        else:
            values_line.append("")

    request = sheet.values().batchUpdate(
        spreadsheetId=get("CONTROLLER_SHEET_DOCUMENT_ID"),
        body={
            "valueInputOption": "USER_ENTERED",
            "data": [
                {
                    "range": range,
                    "values": [values_line],
                },
            ],
        },
    )

    try:
        request.execute()
    except HttpError as err:
        if err.status_code == 429:
            click.echo("Too many requests")
            click.echo(err.error_details)
            click.echo("haunts will now pause for a while ⏲…")
            time.sleep(60)
            click.echo("Retrying…")
            request.execute()
        else:
            raise


def sync_report(config_dir, month, days=[], projects=[], allowed_actions=[]):
    """Open a sheet, analyze it and populate calendars with new events."""
    # The ID and range of the controller timesheet
    creds = get_credentials(config_dir, SCOPES, "sheets-token.json")
    service = build("sheets", "v4", credentials=creds)

    # Call the Sheets API
    sheet = service.spreadsheets()

    click.echo("Started calendars synchronization")

    try:
        document_id = get("CONTROLLER_SHEET_DOCUMENT_ID")
    except KeyError:
        click.echo(
            "A value for CONTROLLER_SHEET_DOCUMENT_ID is required but "
            "is not specified in your ini file"
        )
        sys.exit(1)

    try:
        data = (
            sheet.values()
            .get(
                spreadsheetId=document_id,
                range=f"{month}!A2:ZZ",
                valueRenderOption="UNFORMATTED_VALUE",
            )
            .execute()
        )
    except HttpError as err:
        click.echo(Back.RED + f'Sheet "{month}" not found or not accessible.' + Style.RESET_ALL)
        click.echo(err.error_details)
        sys.exit(1)

    calendars = get_calendars(sheet)
    sync_events(
        config_dir,
        sheet,
        data,
        calendars,
        days=days,
        month=month,
        projects=projects,
        allowed_actions=allowed_actions,
    )
