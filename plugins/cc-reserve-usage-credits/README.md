# cc-reserve-usage-credits

Stop long Claude Code sessions just short of your plan limit, with the work saved, so usage
credits are only spent on purpose.

You leave a session working for three hours. Somewhere in the second hour it reaches the
5-hour plan limit in the middle of a step. If usage credits are off, it stalls there with
nothing saved and nothing reported. If they are on, it keeps going on paid usage and nobody
decided to spend that money. Claude cannot see either outcome coming, because a session is not
told how much of the plan is used.

**Usage credits** (called extra usage on some plans) are pay-as-you-go usage that a plan can
switch on, so that work continues after a plan limit is reached. They are billed on top of the
plan.

This plugin, called the guard from here on, gives the session that number and acts on it:

1. **Below 90% of a plan limit:** it stays out of the way.
2. **At 90%:** Claude is told to finish the step it is on, run its checks, save and report.
3. **At 97%:** new work is blocked. The session gets the rest of that turn to save and report,
   and the message says when the limit resets.

If the work cannot wait for the reset, you type one command in that chat (a chat here means
one Claude Code session) and it carries on, using usage credits if the plan has them. Only a
person can type it.

**Who it is for:** anyone who runs long or unattended Claude Code sessions close to a 5-hour
or weekly limit, with or without usage credits. Without credits, the gain is a clean stop
instead of a stall mid-step. With credits, it is also that they are kept for the work you
choose.

**Will it guard you?** That depends on where you work and on your plan, because the guard
needs a way to read your usage:

| You work in | On this plan | How the guard reads usage | Needs access to your login? |
|---|---|---|---|
| The desktop app | Any | The app's own usage tool | No |
| A terminal | Pro, Max or Ultra | The status line | No |
| A terminal | Team or Enterprise | Your Claude Code login | Yes, and only if you agree |

If you are in the last row and say no, terminal sessions on that plan are not guarded (the
desktop app still is), and nothing is read or sent. If you say yes, the guard sends your
stored login to one Anthropic address, the one behind `/usage`, which Anthropic does not
document publicly; and as with any plugin, an update replaces the code that does this. The
details are under "The login source, plainly".

**Know before you install:**

- It needs a `python3` command and a short setup in a session. Until setup shows a live
  reading, nothing is guarded.
- It is a brake inside Claude Code, not a billing control. Keep a spend limit as the backstop.

## How this differs from the plan's own controls

| Control | What it does | What it leaves out |
|---|---|---|
| Usage credits switched off | Work stops when the limit is reached. | The stop comes mid-step, with nothing saved or reported, and there is no way to let one chat through. |
| A monthly spend limit | Caps the total spent on credits. | It does not choose which work gets the credits: the first long session to hit the limit spends them. |
| A line in your instructions file telling Claude to watch usage | Costs nothing. | Claude cannot see the usage figure, so it cannot follow the instruction. |
| This guard | Tells each session to save and report as the limit nears, then blocks new work just before it, and lets through only the chat where you typed the override. | It only works where it can get a usage reading (see "When nothing is guarded"), and it is advice and a brake, not a billing control. |

## Getting started

1. **Check for Python.** The guard needs Python 3.8 or later, reachable as `python3`, and
   nothing else.

   ```bash
   python3 --version
   ```

   If there is no `python3` command the hooks cannot start, and sessions run unguarded with no
   warning. This is common on Windows, where Python is often installed as `python` or `py`
   only. It has to be a real `python3.exe`: Claude Code starts hooks without a shell, so an alias
   or a `.bat` file does not work. One way, in PowerShell, is to copy the one you have:

   ```powershell
   $p = (Get-Command python).Source; Copy-Item $p (Join-Path (Split-Path $p) python3.exe)
   ```

   Then restart Claude Code. Windows has had automated tests only, not a real session, so
   check for a live reading before you rely on it there.

2. **Install.**

   ```bash
   claude plugin marketplace add njvil/cc-reserve-usage-credits
   ```

   ```bash
   claude plugin install cc-reserve-usage-credits@cc-reserve-usage-credits-marketplace
   ```

3. **Find out which plan you are on,** if you do not know. In a session, `/status` shows the
   account and plan. Together with where you work, it decides how the guard reads your usage:
   see the table under "Will it guard you?" above.

4. **Run setup.** Start a new session and type `/cc-reserve-usage-credits:setup`. It works out the
   source with you, asks before it changes any setting or touches the login, lets you keep or
   change the two percents, and finishes by showing a live reading, for example "5-hour plan
   limit at 42%, from the status line". That reading is the sign that the guard is watching.
   If setup ends without one, it says "not guarded" and names what is missing. With the
   status line, the first reading only arrives after Claude's next reply in a terminal
   session: send one message, then ask setup to "show the status", and look for a current
   reading before you rely on the guard.

5. **Carry on working.** You will not hear from the guard again until a limit is near.

### What a stop looks like

At the stop percent, Claude's next piece of new work is refused with a message like this. You see
a short version of it. Claude can use the rest of the turn to save and report; if it tries new
work again, the turn ends.

> cc-reserve-usage-credits: 5-hour plan limit at 97% (resets in 1h 12m). New work is blocked so
> this session does not run past the limit and into usage credits. Reading files (Read, Grep,
> Glob) and saving state (Write, Edit, a plain git add or commit) are still allowed; other
> shell commands, tests included, are not. Finish checking what is already done, save it, report
> where things stand, and stop. The limit resets at about 14:30. After that,
> send any message in this chat to carry on.

You then have three choices:

| Choice | What it costs |
|---|---|
| Wait for the reset, then send any message in the chat. | Nothing but time. |
| Use a free limit reset, if your plan was given one (Settings > Usage > Limit resets in Claude on the web, desktop or mobile). | Nothing. |
| Spend credits on this chat: type `/cc-reserve-usage-credits:override` as your whole message. | Usage credits, for as long as the chat keeps working. |

The rest of this page is reference. Read it when you need it.

## What it does, in detail

| Fullest plan limit | What happens |
|---|---|
| Below 90% | No wind-down and no block. The only things the guard may say are listed under "Other notices". |
| 90% and above | Claude is told to start no new step, finish the one it is on, run the checks that settle the work already done (tests and other commands now, because they are blocked at the stop percent), save state and report. You see a one-line notice. |
| 97% and above | New work is blocked. The first refusal leaves the turn open so Claude can save and report; trying new work again ends it. Still allowed: the file-reading tools (Read, Grep, Glob, and LS and NotebookRead where they exist); Write, Edit and NotebookEdit; `git add`, `git commit`, `git status` and `git diff`; asking you a question and keeping the to-do list; the desktop app's usage tool; and this plugin's own setup skill and `status` report. Everything else is refused, including other shell commands, tests, web access and starting subagents. |
| You type `/cc-reserve-usage-credits:override` | The guard lifts for that one chat and Claude Code shows a line confirming it. It has to be your whole message, so quoted text never triggers it. Claude cannot type it for you: a scheduled task or a message from another session with the same text lifts nothing. |
| You type `/cc-reserve-usage-credits:override off` | The override is taken back and the chat is guarded again. |
| The chat spends its credit allowance | If you set one, new work is blocked again once that chat has spent that much in usage credits. Typing the override again allows the same amount again. |

The percent is how much of a plan limit is used. The guard watches every limit (the 5-hour one
and each weekly one) and acts on whichever is fullest. Usage credits are not part of that
percent: they are what gets spent after a limit reaches 100%.

**A limit for one model** (a Fable-only weekly limit, say) counts only in sessions that run that
model. Claude Code tells hooks the model from version 2.1.345 on; with an older version such a
limit counts for every session, to be safe.

**How long a block lasts.** Until the limit resets, or until a newer reading shows less, which is
what happens after a free limit reset. It does not run out because the reading is old.

**A "chat"** here means one Claude Code session.

**How long an override lasts.** It belongs to the session it was typed in; a new session
starts guarded. It ends once every limit that was at or above the stop percent when you typed
it has reset, and never later than eight days. If none was that full, it ends when the 5-hour
limit resets, and after five hours at the latest. The line that confirms it gives the time.
While it lasts, that chat gets no wind-down message either. To end it sooner, type
`/cc-reserve-usage-credits:override off`; to cap what it can spend, set a credit allowance.

**The git commands** may be chained with `&&` or `;`, follow a `cd`, and use a here-document
commit message. Nothing else may be mixed in.

**While blocked, a session cannot write** to the guard's state folder, installed plugins, a Claude
settings file (`settings.json` or `settings.local.json`, in your Claude config folder or in any
project's `.claude` folder), or git's own files (anything in `.git`, and your git config). Write and Edit to other files are allowed, wherever
they are.

**Subagents.** A subagent's tool calls pass through the same hooks, so a subagent is wound
down and blocked like the session that started it. Starting a new subagent counts as new work
and is refused while blocked.

**Sessions on an API key or a cloud provider** (`ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`,
Bedrock, Vertex or Foundry set in the environment) are not billed to a plan, so the guard leaves
them alone, unless Claude Code gives that session plan usage. A key that comes from an
`apiKeyHelper` setting is not noticed.

### Other notices

All of the guard's messages to Claude arrive after a tool call, so a session that is only
talking hears nothing. The wind-down message repeats at most every ten minutes.

- With no usage source, one terminal session a day (the first to run a tool) is told that the
  guard is not watching.
- A desktop session with no current reading is asked to call the usage tool, about every ten
  minutes while it is working. From 75% up it is asked every two minutes, so that a fast
  session does not run past the limit between two readings.
- When the terminal and the desktop app are known to be on different plans, one session a day
  says so, and only while usage is below the wind-down percent.

## When nothing is guarded

The guard can only act on a reading. Without one it does nothing: no warning at 90%, no block
at 97%. That is the case when:

- setup has not been run, or ended without a reading;
- you work in a terminal on a Team or Enterprise plan and the login source is off or has
  stopped working;
- a run has no status line and no desktop usage tool, such as a headless run (`claude -p`) or
  a scheduled one, and the login source is off;
- there is no `python3` command, or the hook fails for any reason. It fails open: the session
  carries on.

To see where a session stands, run `/cc-reserve-usage-credits:setup` and ask for the status. A
line reading "Current reading: none. NOT GUARDED" means what it says. With the status line
source, the status line itself shows the reading (for example `5h 42% | wk 61%`) for as long
as the guard is watching, unless setup kept a status line of your own, which then shows
whatever yours shows.

## Where the usage figure comes from

Claude Code does not hand a usage figure to hooks directly. There are three sources. The first
two need no access to your login.

| Source | Works where | What it needs |
|---|---|---|
| Status line data | Terminal sessions. Claude Code documents this data for Pro, Max and Ultra plans. | A status line command (setup offers to add it). |
| The desktop app's usage tool (`mcp__ccd_session_mgmt__get_usage`) | The desktop app, on any plan it reports. | Nothing. The guard records the figure whenever a session calls the tool. A tool from another server with a similar name is ignored. |
| Your Claude Code login | Anywhere you are logged in, including Team plans in the terminal. | Your explicit opt-in. Off by default. |

Readings are filed per plan. A desktop session is told its plan by the app. A terminal session
learns its plan by asking Claude Code (`claude auth status`), at most once an hour. So a
terminal session and a desktop session on the same plan share one reading, and a personal and
a team plan do not mix. Two things to know: for up to an hour after you run `/login` to switch
plans, a terminal session may still file its reading under the old plan; and if Claude Code
gives no answer, terminal sessions fall back to one shared record.

**The status line.** Setup adds a `statusLine` entry to your Claude `settings.json`, only
after you agree. The line shows the reading, for example `5h 42% | wk 61%`. If you already
have a status line, setup keeps it: your command still draws the line, and the guard reads the
same data first. The entry then looks like this, with your own command at the end:

```
python3 -I "<state folder>/cc_reserve_usage_credits.py" statusline --then 'your-existing-command'
```

### When the terminal and the desktop app are on different plans

The command-line tool and the desktop app each keep their own login, so they can be on
different plans (a personal one and a team one, say). Usage in a terminal session then counts
against a different plan's limits and usage credits than the ones the desktop app shows, which
is easy to miss. The guard flags it:

- `/cc-reserve-usage-credits:setup` and the `status` and `plans` commands say whether the two are
  on the same plan.
- While they differ, a session tells you so once a day. Before it does, it asks Claude Code
  again, so the note stops once you have switched.

To learn the terminal login's plan the guard runs `claude auth status`. It does not open the
login itself for this, and of the answer it keeps only the plan's id and type. The desktop
app's plan is recorded the first time a desktop session uses a tool with the plugin on. To put
the terminal on the desktop app's plan, run `/login` in a terminal session.

### The login source, plainly

This source is off until you turn it on. To turn it on, run `/cc-reserve-usage-credits:setup` and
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
- when the network is down, one tool call every two minutes can pause for about eight seconds
  while the request times out;
- on a computer where the stored login belongs to a different plan than the session, the guard
  refuses to use it for that session;
- you are trusting this plugin's code with that access for as long as the source is on. A
  plugin update replaces the code, so if you keep automatic updates on, read `CHANGELOG.md`
  when the version changes: anything that alters what is sent or stored is called out there.

That address is the one behind `/usage`. Anthropic does not document it publicly, so it may
change or stop working without notice; if it does, the guard records the failure and falls back
to the other sources. Turn the source off at any time: run `/cc-reserve-usage-credits:setup` and say you
want the login source off, or set `CC_RESERVE_USAGE_CREDITS_LOGIN_SOURCE=off` in your environment.

## What leaves your computer, and what is kept on it

**Sent out by the plugin:** nothing, until you say yes to the login source. Setup then makes
one request to try it, and with the source on the same request repeats about every two
minutes. It is the only request the plugin ever makes: your stored Claude Code login, to
`https://api.anthropic.com/api/oauth/usage`. There is no telemetry and no other address in
the code.

**Run by the plugin:** `claude auth status`, to learn which plan the terminal login is on (at
most once an hour in a terminal session, its status line included; once a day when a session
checks whether the two plans still differ; and when you run setup, `status` or `plans`). What
that command does is Claude Code's own behaviour, not this plugin's. And, if you asked setup to
keep an existing status line, your own status line command.

**Kept on disk**, in `cc-reserve-usage-credits/` inside the Claude config folder (`~/.claude`
unless `CLAUDE_CONFIG_DIR` is set). On macOS and Linux the folder is private to your user
account; on Windows it has the usual permissions of its parent folder.

- `cache.json`: the latest usage reading for each plan (percent used, reset times, credit
  spend if reported, the last login-source error by name), filed under the plan's organisation
  id; the ids of chats that were warned, blocked or overridden, with the time; each chat's model
  and the cost and usage figures it last reported; the plan id last seen for the desktop app and
  the plan id and type last reported for the terminal login; and the times of the last
  once-a-day notices. The chat entries expire by themselves.
- `config.json`: your saved choices (the wind-down and stop percents, the credit allowance, the
  phrase and login-source switches).
- a copy of the script, if you use the status line source, so the status line keeps working
  across plugin updates. The plugin brings the copy up to date after an update.

The login itself is never stored there.

The whole plugin is one Python file with no dependencies, so you can read exactly what it does:
`plugins/cc-reserve-usage-credits/scripts/cc_reserve_usage_credits.py`.

## Spending credits on purpose

By default an override has no cap: the chat works for as long as the override lasts. To cap
it, set a credit allowance. It is the amount of usage credits one chat may spend after an
override. In a session, run `/cc-reserve-usage-credits:setup` and say what you want, for example
"set the credit allowance to 5". With an allowance set, an override goes like this:

1. You type the override. The chat may now spend up to the allowance in usage credits.
2. At three quarters of the allowance the session is told to finish its step and save.
3. When the allowance is spent, new work is blocked again; reading files and saving state stay
   allowed.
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
The line Claude Code shows when an override is accepted is the only warning. The phrase also
lacks the command's protection: a scheduled task or another session's message that consists of
those words lifts the guard too.

## Resets

`/cc-reserve-usage-credits:setup` lists every plan window (5-hour, weekly, and model-only weekly
limits, which cover one model only) with the local time it resets, so you can decide whether to
wait or spend.

Claude sometimes gives a plan a free limit reset. The guard cannot see whether you have one,
because none of its sources report it. When it blocks, it reminds you where to look: Settings >
Usage > Limit resets in Claude on the web, the desktop app or the mobile app. After you use
one, the guard lifts by itself on the next reading: in the desktop app Claude is told to take one
when you send a message, and in a terminal the figure updates after Claude's next reply.

## Settings

The way to change a setting after install is `/cc-reserve-usage-credits:setup` in a session: say
what you want changed ("wind down at 85", "set the credit allowance to 5", "show the status")
and it runs the command for you. An environment variable wins over a saved value.

| Setting | Default | Meaning |
|---|---|---|
| Wind-down percent (`set warn N`, or `CC_RESERVE_USAGE_CREDITS_WARN`) | 90 | Percent at which Claude is told to wind down. |
| Stop percent (`set stop N`, or `CC_RESERVE_USAGE_CREDITS_STOP`) | 97 | Percent at which new work is blocked. The `set` commands refuse a stop percent that is not above the wind-down percent. If environment values give such a pair anyway, the stop percent holds and there is no separate wind-down. |
| Credit allowance (`set allowance N` or `off`, or `CC_RESERVE_USAGE_CREDITS_ALLOWANCE`) | no cap | Usage credits one chat may spend after an override. |
| Override phrase (`set phrase on` or `off`, or `CC_RESERVE_USAGE_CREDITS_PHRASE=on`) | off | Whether typing `continue anyway` also lifts the guard. The command `/cc-reserve-usage-credits:override` always does. |
| `CC_RESERVE_USAGE_CREDITS=off` | | Switches the guard off for that session. |
| A file named `off` in the state folder (`cc-reserve-usage-credits/` in the Claude config folder) | | Switches the guard off everywhere. |
| `CC_RESERVE_USAGE_CREDITS_LOGIN_SOURCE=on` or `off` | | Overrides the saved login-source choice. |

The names in brackets are commands of the plugin's script, which setup runs for you. So are
`status` (what is set and the current reading), `plans` (whether the terminal and the desktop
app are on the same plan), `check` (try the login source once and print the plan windows) and
`login-source on|off`. From a copy of this repository you can run them yourself, for example:

```bash
python3 plugins/cc-reserve-usage-credits/scripts/cc_reserve_usage_credits.py status
```

## Limits worth knowing

- The guard is a brake for a cooperating session, not a sandbox. Before a session is blocked,
  nothing stops a shell command from changing the guard's files or your settings.
- Readings below the stop percent expire after 10 minutes (an hour for a weekly-only plan that
  is far from its limit). One at or above it holds until its limit resets or a newer reading
  arrives.
- The settings cannot be changed from a blocked chat. Run the `set` command in your own
  terminal, or type the override first.
- `git commit` runs your repository's own hooks, including ones kept in ordinary project files
  (a `.husky` folder, say), which a blocked session may still write.
- On macOS and Linux, Claude Code may not offer the Grep and Glob tools; Read is always there.
  A blocked session that needs to search can still read files one by one.
- The credit allowance uses cost and spend figures no older than 15 minutes, sampled each time
  that chat runs a tool. Spend between two samples is counted at the next one, so a chat can
  pass its allowance by the cost of one step before it is blocked. Whether a subagent's spend
  shows up in its parent chat's cost figure has not been tested.
- The hooks start Python on every prompt and twice per tool call. Each start
  took about 30 milliseconds on an Apple laptop and 60 on a small cloud machine, so expect about
  60 to 120 milliseconds per tool call.
- Hooks and the status line write one small cache file; writes are locked and merged so one
  does not undo another.
- On macOS with `CLAUDE_CONFIG_DIR` set, the login source reads only the credentials file, not
  the Keychain.

## Turning it off, and uninstalling

- One session: set `CC_RESERVE_USAGE_CREDITS=off` in its environment.
- Everywhere, for now: create an empty file named `off` in the state folder.
- For good:

```bash
claude plugin uninstall cc-reserve-usage-credits@cc-reserve-usage-credits-marketplace
```

```bash
claude plugin marketplace remove cc-reserve-usage-credits-marketplace
```

Uninstalling leaves two things behind for you to remove. First, if setup added a `statusLine`
entry to your Claude `settings.json`, delete that entry (or put your own command back). Then
delete the state folder:

```bash
rm -r ~/.claude/cc-reserve-usage-credits
```

## Problems

Run `/cc-reserve-usage-credits:setup` first: it reports what the guard can see and why not. If that
does not settle it, open an issue on the repository you installed the plugin from. Include what
you expected, what happened, your operating system and Python version, and the status report
(ask setup to "show the full status output") with two lines removed: "Plan record", because
it holds your plan's organisation id, and "State folder", because the path usually holds your
user name.
Never include a login, token or key.

## Tests

```bash
python3 tests/test_cc_reserve_usage_credits.py
```

The tests use a throwaway config folder, a made-up login and a stand-in for the `claude`
command; none touches the network or a real account. `CHANGELOG.md` lists what changed in each
version.

## License

MIT
