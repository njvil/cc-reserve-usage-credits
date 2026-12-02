# Changelog

Every release bumps `version` in `plugins/reserve-usage-credit/.claude-plugin/plugin.json` and
gets an entry here. A change to what the guard blocks, allows, stores or sends is called out
under its own heading.

## 0.1.0

First version.

- Winds a session down at 90% of a plan limit and blocks new work at 97%; both percents can be
  changed. Saving state (file edits in the project and plain git saves) stays allowed.
- Three usage sources: the status line, the desktop app's usage tool, and an opt-in login
  source that is off by default.
- `/reserve-usage-credit:override`, typed as a whole message, lifts the guard for one chat. An
  optional typed phrase is off by default.
- An optional credit allowance caps what one chat may spend in usage credits after an override.
- `/reserve-usage-credit:setup` picks a source, asks before touching the login, sets the limits
  and shows a live reading.
- Readings are kept per plan, so a personal and a team plan never share a figure.
- Flags when the terminal's Claude Code login and the desktop app are on different plans: in
  setup, in the `status` and `plans` commands, and once a day in a session.
