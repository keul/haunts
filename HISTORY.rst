History
=======

0.9.1 (unreleased)
------------------

- ``--execute read`` checks if an event is already in the sheet at the same date. An event found at
  another date (because it was rescheduled) is now added, with a warning about the old line


0.9.0 (2026-11-10)
------------------

- Column names can be customized from .ini file
- ``--execute read`` can also read events from Proton Calendar, through `proton-cli <https://proton-cli.lerchster.dev/>`_.
  Enable it with the ``PROTON_CLI`` option
- Proton events not in a configured calendar get the project of their organizer, when it's a
  calendar in the config sheet. Proton copies of events already read from Google are skipped
- Events you answered "maybe" are now read, from Google Calendar too (only declined events are skipped)
- Proton events you declined or are not invited to are skipped, like for Google.
  Requires proton-cli 5.4.0 or later (checked at start, a warning is printed for older versions).
  New ``PROTON_EMAIL`` option, when your Proton address is not ``USER_EMAIL``
- New ``READ_FROM_SERVICES`` option and ``--skip`` parameter, to choose calendar services
  used by ``--execute read``


0.8.0 (2024-10-08)
------------------

- Improved ``read`` logging
- A bit more verbose messages here and there
- Added warning when event summary is empty
- Added warning when ``TIMEZONE`` is not explicitly set
- Added filters on report (``-f``)

0.7.4 (2024-06-25)
------------------

- Read events: added a bit of verbosity during operations
- Read events fix: do not add events takend by personal calendar user refused to attend

0.7.3 (2024-06-13)
------------------

- Read events fix: do not set the ``I`` flag for unknown projects
- Read events fix: events were not sorted by start time
- Read events fix: events time were read in UTC. Now using proper timezone configured

0.7.2 (2024-05-01)
------------------

- Fixed a bug introduced when with using action sync
- Read events: prevents creation of duplicates
- Read events: now automatically read events from personal calendar

0.7.1 (2024-04-13)
------------------

- read event selection: if user is in invited list, add the event only if she/he accepted or not answered
- read events: do not put event id (I action flag) when event cames from a linked calendar


0.7.0 (2024-04-09)
------------------

- Added ``read`` option to ``--execute``

0.6.0 (2023-03-31)
------------------

- Added ``II`` action

0.5.0 (2022-12-04)
------------------

- Renamed ``--action`` to ``--execute``
- new option:``--action`` to filter by values on "Action" column
- new option:``--overtime`` to just report overtime amount

0.4.0 (2022-12-01)
------------------

- Added ``-p`` parameter, to just act on specific project(s)
- Added ``--action``, and implemented ``report`` action (credits to @gcammarota)
- More detailed logging when deleting events with action ``D``

0.3.1 (2022-11-21)
------------------

- bugfix: if a row uses an ``I`` action, everything there is ignored
- When a project is not found: do not stop haunts but skip the line and report that when execution ends.
  Closes #14
- Empty lines now supported.
  Closes #12
- Human readable error message when the sheet is not found.
  Closes #11

0.3.0 (2022-05-02)
------------------

- Fixed: ``START_TIME`` default was not used.
  Closes #4
- New: new action: ``D``
- New: added "Start time" feature.
  Closes #7
- Fix: reduces number of writes.
  Closes #6
- Fix: do not fail badly when max number of requests per minutes is reached.
  See #1
- New: added "--config" for initial env configuration, improved documentation

0.2.1 (2022-02-10)
------------------

- Fixed full day criteria

0.2.0 (2021-07-29)
------------------

- Added support for full-day event

0.1.0 (2021-07-10)
------------------

* Initial release
