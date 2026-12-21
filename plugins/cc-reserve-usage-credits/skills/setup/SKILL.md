---
name: setup
description: Set up cc-reserve-usage-credits - pick where it reads plan usage from, get the user's consent before it touches their Claude Code login, choose the wind-down and stop percentages and the credit allowance, and prove it has a live reading. Use when the user says "set up cc-reserve-usage-credits", "cc-reserve-usage-credits setup", "the guard has no usage source", "turn on the login source", "is the cc-reserve-usage-credits working", "python3 is not found", or runs /cc-reserve-usage-credits:setup.
---

# cc-reserve-usage-credits setup

The guard can only protect a plan it can see. Your job is to leave the user with one working
usage source and a reading they have seen, or a plain statement that nothing is guarded and
why. Never let setup end sounding finished when there is no reading.

The guard script is `"${CLAUDE_PLUGIN_ROOT}/scripts/cc_reserve_usage_credits.py"`. Run it with `python3`
(`python` or `py -3` on Windows if `python3` is missing). The plugin's hooks call `python3`
themselves: on a computer with no `python3` command the guard does not run at all until one
exists on the PATH, so say that plainly when it comes up. On Windows it must be a real
`python3.exe`: hooks start without a shell, so an alias or a `.bat` file does not work. Copying
`python.exe` to `python3.exe` in the same folder is one way; then restart Claude Code.

## Rules that do not bend

- Never ask the user to paste a token, password or key into the chat, and never read, print or
  copy the login yourself (no `security` command, no opening `.credentials.json`). Only the
  script touches the login, and only after the user said yes in step 3.
- If the user pastes a token, password or key anyway, do not use it and do not repeat it back,
  not even in part. Open your final reply with this: it was not used, it is not needed because the
  login source reads the login Claude Code already stored, and they should treat it as exposed.
- Change the user's settings file only after they agree to that specific change.
- If a command says it cannot read or could not write its state folder, this shell is sandboxed. Do not retry
  it or work around it. Give the user that exact command to run in their own terminal, say that
  nothing was read or saved yet, and carry on when they say it is done. Do not report "no
  reading" in that case: you do not know.
- After you run `status`, a note from the guard's own hook may follow that starts "what the guard
  itself sees". Trust it over the output: a sandboxed shell can show an empty state folder, and so
  "NOT GUARDED", while the guard is working. Report the note's reading; if the two
  differ, add that settings have to be changed from the user's own terminal.
- While the chat is blocked (usage at or above the stop percent) only `status` and `plans` run.
  For any other command give the user the exact line to run in their own terminal, or tell them
  they can type `/cc-reserve-usage-credits:override` first. Do not retry it.
- If a step fails, say what failed in one line and what the user can do. Do not guess a figure.

## Steps

1. **See where things stand.** Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/cc_reserve_usage_credits.py" status`.
   If the user's message already names one change (for example "set the credit allowance to 5",
   "turn the phrase on", "turn the login source off"), go straight to the step that covers it,
   make that change and report the new `status`. Otherwise, if it shows a current reading, tell
   the user the figure and its source, how far it is from the wind-down and stop percents, and
   when that limit resets, and ask whether they want to change anything. If not, stop here.

2. **Work out which sources this session can use**, and tell the user in two or three lines:
   - *Desktop app:* if you have the tool `mcp__ccd_session_mgmt__get_usage`, call it once now. The
     guard records the result by itself. Run `status` again to confirm.
   - *Terminal, on a Pro, Max or Ultra plan:* Claude Code passes plan usage to the status line.
     This is the documented source and needs no login access.
   - *Terminal, on a Team or Enterprise plan, or anywhere the two above give nothing:* the login
     source (step 3).

   If the user does not know their plan, `/status` in a session shows it.

   Then run `... cc_reserve_usage_credits.py plans`.
   - Plans differ: tell the user plainly before going on. Terminal sessions here count against
     a different plan's limits and usage credits than the desktop app shows, and `/login` in a
     terminal session switches the terminal's plan.
   - Same plan: say in one line that a reading taken in the desktop app also guards terminal
     sessions on this computer for the ten minutes it stays current, and the other way round.
     A terminal session still needs a source of its own to be guarded while the app is idle.
   - Could not tell, or the desktop app's plan is not known yet: this is normal on a first run
     and for someone who uses only the terminal or only the desktop app. Say so in one line and
     move on; do not present it as a problem.

3. **Login source: ask first.** Before running anything, ask the user (with a question card if
   you have one) and state all of this:
   - It reads the login Claude Code already stored on this computer (the macOS Keychain, or
     `.credentials.json` in the Claude config folder on Linux and Windows).
   - It sends that login to one address, `https://api.anthropic.com/api/oauth/usage`, about
     every two minutes while a session is working. Nothing else receives it. It is never
     printed or written to disk.
   - That address is the one behind `/usage`. Anthropic does not document it publicly, so it
     can change or stop working without notice.
   - On macOS the first read may show a Keychain prompt asking whether to allow access.
   - When the network is down, one tool call every two minutes can pause for up to eight
     seconds.
   - If the stored login is for a different plan than a session, the guard refuses to use it
     there.
   - They are trusting the plugin's code with this for as long as it is on, and a plugin
     update replaces that code; the changelog calls out any change to what is sent or stored.
   - It can be turned off at any time with `login-source off`.

   If the user says no and this is a terminal on a Team or Enterprise plan, say plainly what
   that means: terminal sessions on this plan will get no wind-down and no block, because the
   guard has no reading there. Sessions in the desktop app are still guarded. Do not press.

   Only on a clear yes: run `... cc_reserve_usage_credits.py check`. It reads the login once and prints the
   plan windows.
   - Exit 0: show the user the windows it printed, then run `... cc_reserve_usage_credits.py login-source on`.
   - "no stored login" or "expired": ask the user to run `/login` in Claude Code themselves,
     then run `check` again. Do not try to sign in for them.
   - "different plan": the stored login is for another plan than this session. Say so; the
     guard will not use it here. Offer the status line or desktop source instead.
   - HTTP error (for example 401 or 403): the address refused this login. Say so and leave the
     login source off.

4. **Status line source (terminal).** Run `... cc_reserve_usage_credits.py statusline-command`. It prints a
   command that stays valid across plugin updates. Then read the user's `settings.json` in the
   Claude config folder:
   - No `statusLine` there: offer to add
     `{"statusLine": {"type": "command", "command": "<the printed command>"}}`. Add it only on a yes.
   - A `statusLine` with a command already exists: keep it. Run
     `... cc_reserve_usage_credits.py statusline-command --then "<their existing command>"` (their
     command exactly as it is in `settings.json`, as one quoted argument). It prints a command
     that gives the guard the usage data and then runs theirs, so their line looks the same.
     Show the user the old and the new entry and offer to replace the `command` value with the
     printed one. Change it only on a yes. If they say no, say plainly that the status line
     source is then not set up and terminal sessions have no reading from it.
   Tell the user the reading appears after the next reply in a terminal session. Until `status`
   shows it, do not say the guard is watching.

5. **Choose the limits.** Do this after a source is settled, not before. Ask the user these
   three things together (one question card if you have one), showing the current value of
   each from `status`. Keep the defaults unless they want a change; "keep the defaults" is a
   complete answer.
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

   Then, as a separate and optional last question:

   - *Override phrase:* off by default. The guard is lifted for one chat by typing the command
     `/cc-reserve-usage-credits:override` as the whole message; only the user can do that. They can
     also switch on a typed phrase, `continue anyway`. Mention it in one line and say you
     recommend leaving it off; go into it only if they are interested. Before they choose tell
     them the caveats in plain words: it is ordinary English, so typing it in answer to an
     unrelated question ("tests fail, continue anyway?") still lifts the guard; a scheduled task
     with those words lifts it too, which it cannot do with the command; it counts at any usage
     level, not only when the chat is blocked; and while it lasts that chat can spend usage
     credits. Claude Code shows a line each time an override is
     accepted, which is the only warning. Recommend leaving it off unless they find the
     command awkward. Switch it on only after they say yes having heard this.

   Save each changed value with `... cc_reserve_usage_credits.py set warn N`, `set stop N`,
   `set allowance N` (or `set allowance off`) and `set phrase on` (or `set phrase off`). The two
   percents are checked against each other at each save: when both go up save `stop` first, when
   both go down save `warn` first. If a `set` is refused, tell the user why in one
   line and ask again; do not pick a value for them.

6. **Prove it.** Run `status` once more and report, in this order:
   - the current reading and its source;
   - every window with when it resets;
   - whether usage credits are on and how much is spent, if the source reports it;
   - what will happen, in plain words with the user's own percents: at the wind-down percent
     Claude is told to finish its step, run its checks, save and report; at the stop percent
     new work is blocked, and only reading files and saving work stay allowed, until the limit
     resets. A limit for one model blocks only sessions on that model;
   - the credit allowance;
   - how to spend credits on purpose: typing `/cc-reserve-usage-credits:override` (and the phrase,
     if they switched it on) as a whole message lifts the guard for that one chat until the
     limits that were full have reset or its allowance is spent, and
     `/cc-reserve-usage-credits:override off` takes it back.

   If there is still no reading, do not report any of that as working. Say "not guarded yet":
   nothing will be warned about or blocked in this kind of session, and name the one thing
   that would change that. If the only thing missing is the first status line reading, tell
   the user to send one more message in a terminal session and then ask you to show the
   status; when they do, run `status` and give them a definite answer, guarded or not.

## Free limit resets

Claude sometimes gives a plan a free limit reset (five-hour, weekly, or Fable-only). The guard
cannot see whether one is available: no source it reads reports that. If the user asks, tell
them where to look and use it: Settings > Usage > Limit resets in Claude on the web, the
desktop app or the mobile app. It cannot be used from inside Claude Code. After a reset is
used, the guard lifts by itself on the next reading. Never claim a reset is or is not
available.

## If the user wants it off

- One session: set `CC_RESERVE_USAGE_CREDITS=off` in the environment.
- Everywhere: create an empty file named `off` in the guard's state folder (`status` prints the
  folder), or disable the plugin.
- Login source only: `... cc_reserve_usage_credits.py login-source off`.
