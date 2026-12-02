# reserve-usage-credit

Keep your usage credits for when you really need them.

A Claude Code plugin for long-running sessions. A session that works for hours, alone or with
subagents, does not notice a plan limit coming (the 5-hour window or a weekly one). It either
stalls until the reset, or, with extra usage switched on, carries on into paid credits without
anyone deciding to spend them. With the guard, the session saves its work and stops just short
of the limit. The credits stay untouched until you say so, for the work that cannot wait for a
reset.

## What it does

| Plan usage | What happens |
|---|---|
| Below 90% | Nothing. The guard stays silent. |
| 90% and above | Claude is told to finish the step it is on, run the checks that settle the work already done, save state and report. |
| 97% and above | New tool calls are blocked and the turn ends. Saving state is still allowed: Write and Edit to your project files, and `git add`, `git commit`, `git status` and `git diff` (chained with `&&` or `;`, after a `cd`, and with a here-document commit message). The message says when the window resets. |
| You type `/reserve-usage-credit:override` | The guard lifts for that one chat until every limit that is full at that moment has reset, and Claude Code shows a line confirming it. This is how you spend credits on purpose. It has to be your whole message, so quoted text never triggers it. Claude cannot type the command for you, and while blocked it cannot edit the guard's own files or your Claude settings. |
| The chat spends its credit allowance | If you set one, new work is blocked again once that chat has spent that much in usage credits. Typing the override again allows the same amount again. |

It watches every plan window (5-hour and each weekly one) and acts on the fullest. A reading is
kept per plan, so switching between a personal and a team plan never mixes their figures.

## Install

```bash
claude plugin marketplace add njvil/reserve-usage-credit
```

```bash
claude plugin install reserve-usage-credit@reserve-usage-credit-marketplace
```

Then, in a session, run `/reserve-usage-credit:setup`. It picks a usage source with you and shows you a
live reading before it finishes.

Requires Python 3.8 or later on `PATH` as `python3`. No other dependencies. On Windows, where
Python is often installed as `python` or `py` only, the hooks will not start until a `python3`
command exists; Windows has had automated tests only, not a real session.

## Where the usage figure comes from

The guard needs a usage figure, and Claude Code does not hand one to hooks directly. There are
three sources. The first two need no access to your login.

| Source | Works where | What it needs |
|---|---|---|
| Status line data | Terminal sessions. Claude Code documents this data for Pro, Max and Ultra plans. | A status line command (setup offers to add it). |
| The desktop app's usage tool (`mcp__ccd_session_mgmt__get_usage`) | The desktop app, on any plan it reports. | Nothing. The guard records the figure whenever a session calls the tool. A tool from another server with a similar name is ignored. |
| Your Claude Code login | Anywhere you are logged in, including Team plans in the terminal. | Your explicit opt-in. Off by default. |

### The login source, plainly

This source is off until you turn it on. When on, the guard:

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

The whole plugin is one Python file with no dependencies, so you can read exactly what it does:
`plugins/reserve-usage-credit/scripts/reserve_usage_credit.py`.

## Spending credits on purpose

By default an override has no cap: the chat works until the full limits have reset. To cap it, set
a credit allowance. It is the amount of usage credits one chat may spend to finish up:

```bash
python3 plugins/reserve-usage-credit/scripts/reserve_usage_credit.py set allowance 5
```

At three quarters of the allowance the session is told to finish its step and save. When the
allowance is spent, new work is blocked again; saving state stays allowed.

### A typed phrase, if you want one

The command is the only override unless you switch on a phrase as well:

```bash
python3 plugins/reserve-usage-credit/scripts/reserve_usage_credit.py set phrase on
```

After that, typing `continue anyway` as your whole message also lifts the guard. It is off by
default because it is ordinary English. If Claude asks "two tests fail, continue anyway?" and
you answer with those words, the guard is lifted for that chat until the next reset, at
whatever usage level you were at, and the chat can then run into usage credits. The line
Claude Code shows when an override is accepted is the only warning. `set phrase off` switches
it back off.

How the spend is measured, in order of preference:

| Measure | Where it comes from | What to know |
|---|---|---|
| This session's cost | The status line data (terminal). | Counts that session only. It is Claude Code's own estimate at API prices, which is how usage credits are billed, and may differ slightly from the bill. It counts from about the point the plan reads as fully used. A `/clear` or a new month restarts the figure, not the amount already counted. |
| The plan's credit spend | The `get_usage` tool or the login source. | Counts every session on the plan, and is only as fresh as the last reading, so a chat can overshoot a little. |

Where neither is reported, an allowance cannot be measured and does not apply; the override
message says so. If usage credits are switched off for the plan, the guard says that too: at
100% the session waits for the reset.

## Resets

`status` lists every plan window (5-hour, weekly, and model-only weekly limits such as a
Fable-only one) with the local time it resets, so you can decide whether to wait or spend.

Claude sometimes gives a plan a free limit reset. The guard cannot see whether you have one,
because none of its sources report it. When it blocks, it reminds you where to look: Settings >
Usage > Limit resets in Claude on the web, the desktop app or the mobile app. After you use
one, the guard lifts by itself on the next reading.

## Settings

`/reserve-usage-credit:setup` asks for the first three and saves them. The matching `set`
commands are `set warn N`, `set stop N`, `set allowance N` (or `off`) and `set phrase on` (or `off`).

| Setting | Default | Meaning |
|---|---|---|
| Wind-down percent (`set warn`, or `RESERVE_USAGE_CREDIT_WARN`) | 90 | Percent at which Claude is told to wind down. |
| Stop percent (`set stop`, or `RESERVE_USAGE_CREDIT_STOP`) | 97 | Percent at which new work is blocked. Must be above the wind-down percent. |
| Credit allowance (`set allowance`, or `RESERVE_USAGE_CREDIT_ALLOWANCE`) | no cap | Usage credits one chat may spend after an override. |
| Override phrase (`set phrase`, or `RESERVE_USAGE_CREDIT_PHRASE=on`) | off | Whether typing `continue anyway` also lifts the guard. The command `/reserve-usage-credit:override` always does. |
| `RESERVE_USAGE_CREDIT=off` | | Switches the guard off for that session. |
| A file named `off` in the state folder | | Switches the guard off everywhere. |
| `RESERVE_USAGE_CREDIT_LOGIN_SOURCE=on` or `off` | | Overrides the saved login-source choice. |

State lives in `reserve-usage-credit/` inside the Claude config folder (`~/.claude` unless
`CLAUDE_CONFIG_DIR` is set): a cache of readings and your saved choices. An environment variable wins over a saved value.

## Limits worth knowing

- With no source set up, the guard does nothing except say so once a day.
- The guard is a brake for a cooperating session, not a sandbox. Once blocked, a session cannot
  write to the guard's state folder, its code or your Claude settings files, and cannot run
  shell commands other than the git ones above. Before that point nothing stops a shell command
  from changing those files. The allowed git commands run your repository's own git hooks.
- The state folder and its files are readable by your user account only.
- Readings from the status line and the `get_usage` tool expire after 10 minutes (an hour for a
  weekly-only plan that is far from its limit). A stale usage reading never blocks anything.
- The credit allowance uses cost and spend figures no older than 15 minutes, sampled each time
  that chat runs a tool. Spend between two samples is counted at the next one, so a chat can
  pass its allowance by the cost of one step before it is blocked.
- Hooks and the status line write one small cache file; writes are locked and merged so one
  does not undo another.
- On macOS with `CLAUDE_CONFIG_DIR` set, the login source reads only the credentials file, not
  the Keychain.
- If any part of the hook fails, it fails open: your session carries on unguarded.

## Tests

```bash
python3 tests/test_reserve_usage_credit.py
```

The tests use a throwaway config folder and a made-up login; none touches the network or a real
account.

## License

MIT
