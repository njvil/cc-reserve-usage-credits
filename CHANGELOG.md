# Changelog

Every release bumps `version` in `plugins/cc-reserve-usage-credits/.claude-plugin/plugin.json` and
gets an entry here. A change to what the guard blocks, allows, stores or sends is called out
under its own heading.

## 0.1.0

First version.

- Winds a session down at 90% of a plan limit and blocks new work at 97%; both percents can be
  changed. While blocked, a session may still read files (Read, Grep, Glob) and save state
  (Write, Edit, plain git saves); it may not write to the guard's files or to a Claude settings
  file, in the config folder or in a project.
- After a blocked session reads a file, the guard reminds it that the block still holds. It no
  longer sends the wind-down note there, which told the session to run shell commands.
- Three usage sources: the status line, the desktop app's usage tool, and an opt-in login
  source that is off by default.
- `/cc-reserve-usage-credits:override`, typed as a whole message, lifts the guard for one chat. An
  optional typed phrase is off by default.
- An optional credit allowance caps what one chat may spend in usage credits after an override.
- `/cc-reserve-usage-credits:setup` picks a source, asks before touching the login, sets the limits
  and shows a live reading.
- Readings are kept per plan, so a personal and a team plan do not share a figure, and a
  terminal session shares the reading of a desktop session on the same plan. A terminal
  session asks Claude Code (`claude auth status`) which plan it is on, at most once an hour.
- An existing status line can be kept: `statusline --then "<your command>"` feeds the guard and
  then runs yours.
- Flags when the terminal's Claude Code login and the desktop app are on different plans: in
  setup, in the `status` and `plans` commands, and once a day in a session.
