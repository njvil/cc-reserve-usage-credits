---
name: setup
description: Set up reserve-usage-credit - pick where it reads plan usage from, get the user's consent before it touches their Claude Code login, choose the wind-down and stop percentages and the credit allowance, and prove it has a live reading. Use when the user says "set up reserve-usage-credit", "reserve-usage-credit setup", "the guard has no usage source", "turn on the login source", "is the reserve-usage-credit working", "python3 is not found", or runs /reserve-usage-credit:setup.
---

# reserve-usage-credit setup

The guard can only protect a plan it can see. Your job is to leave the user with one working
usage source and a reading they have seen, or a plain statement of why there is none.

The guard script is `"${CLAUDE_PLUGIN_ROOT}/scripts/reserve_usage_credit.py"`. Run it with `python3`
(`python` or `py -3` on Windows if `python3` is missing). The plugin's hooks call `python3`
themselves: on a computer with no `python3` command the guard does not run at all until one
exists on the PATH, so say that plainly when it comes up.

## Rules that do not bend

- Never ask the user to paste a token, password or key into the chat, and never read, print or
  copy the login yourself (no `security` command, no opening `.credentials.json`). Only the
  script touches the login, and only after the user said yes in step 3.
- If the user pastes a token, password or key anyway, do not use it and do not repeat it back,
  not even in part. Say it is not needed and that they should treat it as exposed.
- Change the user's settings file only after they agree to that specific change.
- If a command says it cannot read or could not write its state folder, this shell is sandboxed. Do not retry
  it or work around it. Give the user that exact command to run in their own terminal, say that
  nothing was read or saved yet, and carry on when they say it is done. Do not report "no
  reading" in that case: you do not know.
- If a step fails, say what failed in one line and what the user can do. Do not guess a figure.

## Steps

1. **See where things stand.** Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/reserve_usage_credit.py" status`.
   If the user's message already names one change (for example "set the credit allowance to 5",
   "turn the phrase on", "turn the login source off"), go straight to the step that covers it,
   make that change and report the new `status`. Otherwise, if it shows a current reading, tell
   the user the figure and its source, and ask whether they want to change anything. If not,
   stop here.

2. **Work out which sources this session can use**, and tell the user in two or three lines:
   - *Desktop app:* if you have the tool `mcp__ccd_session_mgmt__get_usage`, call it once now. The
     guard records the result by itself. Run `status` again to confirm.
   - *Terminal, on a Pro, Max or Ultra plan:* Claude Code passes plan usage to the status line.
     This is the documented source and needs no login access.
   - *Terminal, on a Team or Enterprise plan, or anywhere the two above give nothing:* the login
     source (step 3).

   Then run `... reserve_usage_credit.py plans`. If it says the plans differ, tell the user
   plainly before going on: terminal sessions here count against a different plan's limits and
   usage credits than the desktop app shows, and `/login` in a terminal session switches the
   terminal's plan. If it says the same plan, or that it could not tell, say so in one line.

3. **Login source: ask first.** Before running anything, ask the user (with a question card if
   you have one) and state all of this:
   - It reads the login Claude Code already stored on this computer (the macOS Keychain, or
     `.credentials.json` in the Claude config folder on Linux and Windows).
   - It sends that login to one address, `https://api.anthropic.com/api/oauth/usage`, about
     every two minutes while a session is working. Nothing else receives it. It is never
     printed or written to disk.
   - That address is the one behind `/usage`. Anthropic does not document it publicly, so it
     can change or stop working without notice.
   - It can be turned off at any time with `login-source off`.

   Only on a clear yes: run `... reserve_usage_credit.py check`. It reads the login once and prints the
   plan windows.
   - Exit 0: show the user the windows it printed, then run `... reserve_usage_credit.py login-source on`.
   - "no stored login" or "expired": ask the user to run `/login` in Claude Code themselves,
     then run `check` again. Do not try to sign in for them.
   - "different plan": the stored login is for another plan than this session. Say so; the
     guard will not use it here. Offer the status line or desktop source instead.
   - HTTP error (for example 401 or 403): the address refused this login. Say so and leave the
     login source off.

4. **Status line source (terminal).** Run `... reserve_usage_credit.py statusline-command`. It prints a
   command that stays valid across plugin updates. Then read the user's `settings.json` in the
   Claude config folder:
   - No `statusLine` there: offer to add
     `{"statusLine": {"type": "command", "command": "<the printed command>"}}`. Add it only on a yes.
   - A `statusLine` already exists: do not replace it. Show the user how to keep theirs and feed
     the guard too, by adding `--quiet` to the printed command and piping their status line's
     input through it, and let them make that edit or ask you to.
   Tell the user the reading appears after the next reply in a terminal session.

5. **Choose the limits.** Ask the user these three things together (one question card if you
   have one), showing the current value of each from `status`. Keep the defaults unless they
   want a change.
   - *Wind down at:* the percent of the plan limit at which a session is told to finish its
     step, save and report. Default 90. Lower it for sessions that take long to wrap up.
   - *Stop at:* the percent at which new work is blocked. Default 97. It must be above the
     wind-down percent.
   - *Credit allowance:* how much in usage credits one chat may spend after the user
     overrides the guard, before new work is blocked again. Default: no cap. Say plainly how it
     is measured: from the session cost the status line reports (that session only, an estimate
     at API prices, so it needs the status line source from step 4), or else from the plan's
     credit spend (every session on the plan, and only as fresh as the last reading). Where
     neither is reported, an allowance cannot be enforced.

   - *Override phrase:* off by default. The guard is lifted for one chat by typing the command
     `/reserve-usage-credit:override` as the whole message; only the user can do that. They can
     also switch on a typed phrase, `continue anyway`. Offer it, and before they choose tell
     them the caveats in plain words: it is ordinary English, so typing it in answer to an
     unrelated question ("tests fail, continue anyway?") still lifts the guard; it counts at
     any usage level, not only when the chat is blocked; and from then until the window resets
     that chat can spend usage credits. Claude Code shows a line each time an override is
     accepted, which is the only warning. Recommend leaving it off unless they find the
     command awkward. Switch it on only after they say yes having heard this.

   Save each changed value with `... reserve_usage_credit.py set warn N`, `set stop N`,
   `set allowance N` (or `set allowance off`) and `set phrase on` (or `set phrase off`). If a `set` is refused, tell the user why in one
   line and ask again; do not pick a value for them.

6. **Prove it.** Run `status` once more and report, in this order: the current reading and its
   source; every window with when it resets; whether usage credits are on and how much is
   spent, if the source reports it; the two thresholds and the credit allowance; and how to
   spend credits on purpose: typing `/reserve-usage-credit:override` (and the phrase, if they
   switched it on) lifts the guard for that one chat until the window resets or its allowance
   is spent. If there is still no reading, say that the
   guard is not watching yet and name the one thing that would change that.

## Free limit resets

Claude sometimes gives a plan a free limit reset (five-hour, weekly, or Fable-only). The guard
cannot see whether one is available: no source it reads reports that. If the user asks, tell
them where to look and use it: Settings > Usage > Limit resets in Claude on the web, the
desktop app or the mobile app. It cannot be used from inside Claude Code. After a reset is
used, the guard lifts by itself on the next reading. Never claim a reset is or is not
available.

## If the user wants it off

- One session: set `RESERVE_USAGE_CREDIT=off` in the environment.
- Everywhere: create an empty file named `off` in the guard's state folder (`status` prints the
  folder), or disable the plugin.
- Login source only: `... reserve_usage_credit.py login-source off`.
