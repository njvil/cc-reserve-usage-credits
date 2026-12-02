# reserve-usage-credit

Keep your usage credits for when you really need them.

A Claude Code plugin for long-running sessions. A session that works for hours, alone or with
subagents, does not notice a plan limit coming (the 5-hour window or a weekly one). It either
stalls until the reset, or, with usage credits switched on, carries on into paid usage without
anyone deciding to spend it. With the guard, the session saves its work and stops just short
of the limit. The credits stay untouched until you say so, for the work that cannot wait for a
reset.

**Usage credits** (called extra usage on some plans) are pay-as-you-go usage that a plan can
switch on, so that work continues after a plan limit is reached. They are billed on top of the
plan.

## What it does

| Fullest plan limit | What happens |
|---|---|
| Below 90% | Nothing. The guard stays silent. |
| 90% and above | Claude is told to finish the step it is on, run the checks that settle the work already done, save state and report. |
| 97% and above | New tool calls are blocked and the turn ends. Saving state is still allowed: Write and Edit to your project files, and `git add`, `git commit`, `git status` and `git diff` (chained with `&&` or `;`, after a `cd`, and with a here-document commit message). The message says when that limit resets; after that time, any message in the chat carries on, unless another limit is also at the stop percent. |
| You type `/reserve-usage-credit:override` | The guard lifts for that one chat until every limit that is full at that moment has reset, and Claude Code shows a line confirming it. This is how you spend credits on purpose. It has to be your whole message, so quoted text never triggers it. Claude cannot type the command for you, and while blocked it cannot edit the guard's own files or your Claude settings. |
| The chat spends its credit allowance | If you set one, new work is blocked again once that chat has spent that much in usage credits. Typing the override again allows the same amount again. |

The percent is how much of a plan limit is used. The guard watches every limit (the 5-hour one
and each weekly one) and acts on whichever is fullest. Usage credits are not part of that
percent: they are what gets spent after a limit reaches 100%. A reading is kept per plan, so
switching between a personal and a team plan never mixes their figures.

A "chat" here means one Claude Code session. An override belongs to the session it was typed
in; a new session starts guarded. There is no command to take an override back: it ends when
the limits that were full have reset, or when the chat has spent its credit allowance.

### How this differs from the plan's own controls

| Control | What it does | What it leaves out |
|---|---|---|
| Usage credits switched off | Work stops when the limit is reached. | The stop comes mid-step, with nothing saved or reported, and there is no way to let one chat through. |
| A monthly spend limit | Caps the total spent on credits. | It does not choose which work gets the credits: the first long session to hit the limit spends them. |
| This guard | Stops each session just before the limit, with its work saved, and spends credits only in the chat where you typed the override. | It is advice and a brake inside Claude Code, not a billing control. Keep a spend limit as the backstop. |

## Install

You need Python 3.8 or later, reachable as `python3`. There are no other dependencies. If
there is no `python3` command the hooks cannot start, and the session runs unguarded with no
warning. This is common on Windows, where Python is often installed as `python` or `py` only;
Windows has had automated tests only, not a real session. Check first:

```bash
python3 --version
```

```bash
claude plugin marketplace add njvil/reserve-usage-credit
```

```bash
claude plugin install reserve-usage-credit@reserve-usage-credit-marketplace
```

Then start a new session and run `/reserve-usage-credit:setup`. Nothing is guarded until setup
has found a usage source: it picks one with you and finishes by showing a live reading (for
example "5-hour limit at 42%"). That reading is the sign that the guard is watching.

## Where the usage figure comes from

The guard needs a usage figure, and Claude Code does not hand one to hooks directly. There are
three sources. The first two need no access to your login.

| Source | Works where | What it needs |
|---|---|---|
| Status line data | Terminal sessions. Claude Code documents this data for Pro, Max and Ultra plans. | A status line command (setup offers to add it). |
| The desktop app's usage tool (`mcp__ccd_session_mgmt__get_usage`) | The desktop app, on any plan it reports. | Nothing. The guard records the figure whenever a session calls the tool. A tool from another server with a similar name is ignored. |
| Your Claude Code login | Anywhere you are logged in, including Team plans in the terminal. | Your explicit opt-in. Off by default. |

Which one applies to you:

- **Desktop app, any plan:** the usage tool. Setup calls it once and you are done.
- **Terminal, on a Pro, Max or Ultra plan:** the status line.
- **Terminal, on a Team or Enterprise plan:** the login source. The status line data is not
  documented for these plans, so do not count on it. If you leave the login source off, or it
  stops working, terminal sessions on these plans run unguarded.

For the status line source, setup adds a `statusLine` entry to your Claude `settings.json`,
and only after you agree. If you already have a status line, setup does not replace it; it
shows you how to pass the same data to the guard alongside yours.

### When the terminal and the desktop app are on different plans

The command-line tool and the desktop app each keep their own login, so they can be on
different plans (a personal one and a team one, say). Usage in a terminal session then counts
against a different plan's limits and usage credits than the ones the desktop app shows, which
is easy to miss. The guard flags it:

- `/reserve-usage-credit:setup` and the `status` and `plans` commands say whether the two are
  on the same plan.
- Once it is known that they differ, a session tells you so once a day.

To learn the terminal login's plan the guard asks Claude Code itself (`claude auth status`); it
does not open the login for this, and it keeps only the plan's id and type. The desktop app's
plan is recorded the first time a desktop session uses a tool with the plugin on. Nothing is
sent anywhere. To put the terminal on the desktop app's plan, run `/login` in a terminal
session.

### The login source, plainly

This source is off until you turn it on. To turn it on, run `/reserve-usage-credit:setup` and
say you want the login source. Setup tells you what follows, asks for a clear yes, reads the
login once and shows you the plan limits it got back before it saves the choice. When on, the
guard:

- reads the login Claude Code already stored on your computer (the macOS Keychain, or
  `.credentials.json` in the Claude config folder on Linux and Windows);
- sends it to one address, `https://api.anthropic.com/api/oauth/usage`, about every two minutes
  while a session is working, and reads the plan windows from the reply;
- never prints the login, never writes it to disk, and sends it nowhere else (redirects are
  refused, so it cannot be forwarded to another host).

Before you opt in, know that:

- on macOS the first read may show a Keychain prompt asking whether to allow access;
- when the network is down, one tool call every two minutes can pause for a few seconds while
  the request times out;
- on a computer where the stored login belongs to a different plan than the session, the guard
  refuses to use it for that session.

That address is the one behind `/usage`. Anthropic does not document it publicly, so it may
change or stop working without notice; if it does, the guard records the failure and falls back
to the other sources. Turn the source off at any time: run `/reserve-usage-credit:setup` and say you
want the login source off, or set `RESERVE_USAGE_CREDIT_LOGIN_SOURCE=off` in your environment.

## What leaves your computer, and what is kept on it

**Sent out:** nothing, unless you switch the login source on. With it on, the only request the
plugin ever makes is the one described above: your stored Claude Code login, to
`https://api.anthropic.com/api/oauth/usage`. There is no telemetry and no other address in the
code.

**Kept on disk**, in `reserve-usage-credit/` inside the Claude config folder (`~/.claude`
unless `CLAUDE_CONFIG_DIR` is set), readable by your user account only:

- `cache.json`: the latest usage reading for each plan (percent used, reset times, credit
  spend if reported), filed under the plan's organisation id; the ids of chats that were warned
  or overridden, with the time; each chat's last reported cost, used for the credit
  allowance; and the plan id and type last seen for the terminal login and for the desktop
  app. The chat entries expire by themselves.
- `config.json`: your saved choices (the wind-down and stop percents, the credit allowance, the
  phrase and login-source switches).
- a copy of the script, if you use the status line source, so the status line keeps working
  across plugin updates.

The login itself is never stored there.

The whole plugin is one Python file with no dependencies, so you can read exactly what it does:
`plugins/reserve-usage-credit/scripts/reserve_usage_credit.py`.

## Spending credits on purpose

By default an override has no cap: the chat works until the full limits have reset. To cap it, set
a credit allowance. It is the amount of usage credits one chat may spend after an override. In
a session, run `/reserve-usage-credit:setup` and say what you want, for example "set the credit
allowance to 5". With an allowance set, an override goes like this:

1. You type the override. The chat may now spend up to the allowance in usage credits.
2. At three quarters of the allowance the session is told to finish its step and save.
3. When the allowance is spent, new work is blocked again; saving state stays allowed.
4. Typing the override again allows the same amount again.

The allowance never applies before an override, because without one the guard stops the chat
before it reaches usage credits at all.

How the spend is measured, in order of preference:

| Measure | Where it comes from | What to know |
|---|---|---|
| This session's cost | The status line data (terminal). | Counts that session only. It is Claude Code's own estimate at API prices, which is how usage credits are billed, and may differ slightly from the bill. It counts from about the point the plan reads as fully used. A `/clear` or a new month restarts the figure, not the amount already counted. |
| The plan's credit spend | The desktop app's usage tool or the login source. | Counts every session on the plan, and is only as fresh as the last reading, so a chat can overshoot a little. |

Where neither is reported, an allowance cannot be measured and does not apply; the override
message says so. If usage credits are switched off for the plan, the guard says that too: at
100% the session waits for the reset.

### A typed phrase, if you want one

The command is the only override unless you switch on a phrase as well (in setup, say "turn the
override phrase on"). After that, typing `continue anyway` as your whole message also lifts the
guard. It is off by default because it is ordinary English. If Claude asks "two tests fail,
continue anyway?" and you answer with those words, the guard is lifted for that chat, for as long as
an override lasts, at whatever usage level you were at, and the chat can then run into usage credits.
The line Claude Code shows when an override is accepted is the only warning.

## Resets

`/reserve-usage-credit:setup` lists every plan window (5-hour, weekly, and model-only weekly
limits, which cover one model only) with the local time it resets, so you can decide whether to
wait or spend.

Claude sometimes gives a plan a free limit reset. The guard cannot see whether you have one,
because none of its sources report it. When it blocks, it reminds you where to look: Settings >
Usage > Limit resets in Claude on the web, the desktop app or the mobile app. After you use
one, the guard lifts by itself on the next reading.

## Settings

The easy way to change a setting is `/reserve-usage-credit:setup` in a session: say what you
want changed and it runs the command for you. An environment variable wins over a saved value.

| Setting | Default | Meaning |
|---|---|---|
| Wind-down percent (`set warn N`, or `RESERVE_USAGE_CREDIT_WARN`) | 90 | Percent at which Claude is told to wind down. |
| Stop percent (`set stop N`, or `RESERVE_USAGE_CREDIT_STOP`) | 97 | Percent at which new work is blocked. Must be above the wind-down percent. |
| Credit allowance (`set allowance N` or `off`, or `RESERVE_USAGE_CREDIT_ALLOWANCE`) | no cap | Usage credits one chat may spend after an override. |
| Override phrase (`set phrase on` or `off`, or `RESERVE_USAGE_CREDIT_PHRASE=on`) | off | Whether typing `continue anyway` also lifts the guard. The command `/reserve-usage-credit:override` always does. |
| `RESERVE_USAGE_CREDIT=off` | | Switches the guard off for that session. |
| A file named `off` in the state folder (`reserve-usage-credit/` in the Claude config folder) | | Switches the guard off everywhere. |
| `RESERVE_USAGE_CREDIT_LOGIN_SOURCE=on` or `off` | | Overrides the saved login-source choice. |

The `set` commands, `status`, `plans`, `check` and `login-source on|off` belong to the script. From a
copy of this repository you can run them yourself, for example:

```bash
python3 plugins/reserve-usage-credit/scripts/reserve_usage_credit.py status
```

## Limits worth knowing

- With no source set up, the guard does nothing except say so once a day. A headless or
  background run with no status line and no usage tool is in that position unless the login
  source is on.
- The guard is a brake for a cooperating session, not a sandbox. Once blocked, a session cannot
  write to the guard's state folder, its code or your Claude settings files, and cannot run
  shell commands other than the git ones above. Before that point nothing stops a shell command
  from changing those files. The allowed git commands run your repository's own git hooks.
- Readings from the status line and the desktop app's usage tool expire after 10 minutes (an
  hour for a weekly-only plan that is far from its limit). A stale usage reading never blocks
  anything.
- The credit allowance uses cost and spend figures no older than 15 minutes, sampled each time
  that chat runs a tool. Spend between two samples is counted at the next one, so a chat can
  pass its allowance by the cost of one step before it is blocked.
- Hooks and the status line write one small cache file; writes are locked and merged so one
  does not undo another.
- The hooks start Python on every prompt and every tool call. That adds a short pause to each
  one.
- On macOS with `CLAUDE_CONFIG_DIR` set, the login source reads only the credentials file, not
  the Keychain.
- If any part of the hook fails, it fails open: your session carries on unguarded.

## Turning it off, and uninstalling

- One session: set `RESERVE_USAGE_CREDIT=off` in its environment.
- Everywhere, for now: create an empty file named `off` in the state folder.
- For good:

```bash
claude plugin uninstall reserve-usage-credit@reserve-usage-credit-marketplace
```

```bash
claude plugin marketplace remove reserve-usage-credit-marketplace
```

Uninstalling leaves two things behind for you to remove: the `reserve-usage-credit/` state
folder in the Claude config folder, and, if setup added one, the `statusLine` entry in your
Claude `settings.json` that points into that folder.

## Problems

Run `/reserve-usage-credit:setup` first: it reports what the guard can see and why not. If that
does not settle it, open an issue on the repository you installed the plugin from. Include what
you expected, what happened, your operating system and Python version, and the status report
(ask setup to "show the full status output") with the "Plan record" line removed, because it
holds your plan's organisation id.
Never include a login, token or key.

## Tests

```bash
python3 tests/test_reserve_usage_credit.py
```

The tests use a throwaway config folder and a made-up login; none touches the network or a real
account. `CHANGELOG.md` lists what changed in each version.

## License

MIT
