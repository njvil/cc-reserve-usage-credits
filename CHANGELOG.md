# Changelog

Every release bumps `version` in `plugins/cc-reserve-usage-credits/.claude-plugin/plugin.json` and
gets an entry here. A change to what the guard blocks, allows, stores or sends is called out
under its own heading.

## 0.2.0

Fixes from a full audit. Each has a test.

### Changes to what the guard blocks and allows

- A block holds until the limit resets or a newer reading shows less. It used to lapse once the
  reading was ten minutes old.
- The first refusal leaves the turn open so the session can save and report. Trying new work
  again ends the turn. It used to end at once, before anything could be saved.
- Only a command a person typed lifts the guard. A scheduled task or another session's message
  with the same text used to lift it. The command now also works in VS Code when a file is open.
- `/cc-reserve-usage-credits:override off` takes an override back.
- An override typed while no limit is full lasts until the 5-hour limit resets, five hours at
  most. It could last for days.
- A limit for one model blocks only sessions on that model (Claude Code 2.1.345 or later).
- Sessions billed to an API key or a cloud provider are left alone.
- While blocked, a session may also ask the user a question, keep its to-do list, load the usage
  tool and show the guard's status. It may no longer write git's own files or installed plugins.
- Three ways to carry another command inside an allowed git command are closed.

### Changes to what is stored

- `cache.json` also holds each chat's model, the usage figures it last reported, and when it was
  last refused. Nothing new is sent.

### Other fixes

- On Windows, text outside the system code page (a curly quote, for example) no longer makes the
  guard skip that call or breaks the status line.
- From 75% up, a desktop session is asked for a fresh figure every two minutes.
- Asking for a figure no longer delays the wind-down note, a failed command brings it too, and it
  repeats every ten minutes, not every two.
- An idle terminal that redraws its status line no longer replaces a newer reading.
- You see a one-line notice when a session winds down or is blocked, and `status` says when the
  guard is switched off, how old the reading is, and when saved settings cannot be read.
- When Claude shows the status from a sandboxed shell that cannot see the state folder, the hook
  adds the real reading. It used to look unguarded.
- Damaged saved settings are never overwritten, and a wrong value in the cache no longer switches
  the guard off.
- A plugin update also updates the status line's copy of the script.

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
