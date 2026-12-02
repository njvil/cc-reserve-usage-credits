#!/usr/bin/env python3
"""cc-reserve-usage-credits: wind Claude Code sessions down before a plan limit (5-hour or weekly) is hit,
so work does not spill into paid usage credits unless you choose to spend them.

As a hook (no arguments; reads the hook event on stdin):
  PostToolUse       records the figure when a session calls a get_usage tool; at >= WARN % tells
                    the model to wrap up.
  PreToolUse        at >= STOP % denies new work and ends the turn (saving state stays allowed).
  UserPromptSubmit  at >= STOP % adds a note so the model answers briefly without tools; the
                    typed command /cc-reserve-usage-credits:override lifts the guard for that chat
                    until every limit that is full has reset (so does the phrase "continue anyway", if switched on).

As a command:
  cc_reserve_usage_credits.py status              what the guard knows now, and from which source
  cc_reserve_usage_credits.py statusline [--quiet]  status line command: records the plan usage Claude Code
                                     passes on stdin, prints a short usage line; with
                                     --then "<command>" it hands the same input to a status
                                     line command you already had and prints that instead
  cc_reserve_usage_credits.py check               read the Claude Code login once and ask Anthropic for the
                                     plan usage; prints the windows, never the token
  cc_reserve_usage_credits.py login-source on|off turn the login source on or off
  cc_reserve_usage_credits.py plans               say whether the terminal's Claude Code login and the
                                     desktop app are on the same plan (exit 0 same, 2 different,
                                     1 not known); `status` prints the same lines
  cc_reserve_usage_credits.py set warn N   percent at which sessions wind down (saved)
  cc_reserve_usage_credits.py set stop N   percent at which new work is blocked (saved)
  cc_reserve_usage_credits.py set allowance N|off
                                     usage credits one chat may spend after an override
                                     before new work is blocked again (off = no cap)
  cc_reserve_usage_credits.py set phrase on|off
                                     also accept the typed phrase "continue anyway" as an
                                     override (off by default: it is easy to type by accident)
  cc_reserve_usage_credits.py statusline-command  copy this script to the state folder (a path that survives
                                     plugin updates) and print the status line command to use

Usage sources. A reading belongs to one plan (organisation); the cache keeps one record per plan,
so sessions on the same plan share a reading and a session on another plan never sees it.
  1. Status line data (documented). Claude Code passes rate_limits to the status line command.
  2. A get_usage tool result (the desktop app has one), captured when any session calls it.
  3. The Claude Code login (OFF unless you turn it on). Reads the login Claude Code stored on
     this machine (macOS Keychain, or .credentials.json in the Claude config folder) and sends
     it to https://api.anthropic.com/api/oauth/usage, the endpoint behind /usage. That endpoint
     is not publicly documented and may change. The token goes nowhere else (redirects are
     refused) and is never printed, logged or written.

Every plan window counts: the 5-hour one and each weekly one. The guard acts on the fullest
window and names it. A reading stops counting once its window's reset time has passed.

Off switches: env CC_RESERVE_USAGE_CREDITS=off, or a file named "off" in the state folder.
Thresholds: saved with "set warn" / "set stop" (defaults 90 and 97); the env variables
CC_RESERVE_USAGE_CREDITS_WARN and CC_RESERVE_USAGE_CREDITS_STOP win over the saved values.
Credit allowance: saved with "set allowance"; env CC_RESERVE_USAGE_CREDITS_ALLOWANCE wins. It is
measured from the session cost the status line reports (this session only, an estimate at API
prices) or, failing that, from the plan's usage-credit spend (every session on the plan).
CC_RESERVE_USAGE_CREDITS_LOGIN_SOURCE=on|off overrides the saved login-source setting.
State folder: <Claude config folder>/cc-reserve-usage-credits (cache.json, config.json).
Any error in hook mode fails open: the hook does nothing.
"""
import copy
import json
import os
import re
import shlex
import subprocess
import sys
import time
import urllib.request

BASE = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
STATE = os.path.join(BASE, "cc-reserve-usage-credits")
CACHE = os.path.join(STATE, "cache.json")
CONFIG = os.path.join(STATE, "config.json")
OFF_FILE = os.path.join(STATE, "off")
USAGE_URL = "https://api.anthropic.com/api/oauth/usage"
FETCH_SECS = 120          # how often to retry the login source
FIGURE_SECS = 600         # how long a status line or get_usage reading counts as current
SLOW_FIGURE_SECS = 3600   # the same, for a weekly-only plan while it is below NEAR
SLOW_MIN_RESET_SECS = 6 * 3600  # a window that resets sooner than this is never "slow"
NUDGE_SECS = 600          # reminder interval per session
NUDGE_SECS_NEAR = 120     # reminder interval once the last reading is >= NEAR
HINT_SECS = 86400         # how often to say that no usage source is set up
KEEP_SECS = 7 * 86400     # per-session notes older than this are dropped
NEAR = 75.0
ALLOWANCE_NEAR = 0.75     # share of the credit allowance at which the session is told to finish
SPEND_SECS = 900          # how long a cost or credit-spend figure counts as current
CREDITS_FROM = 99.5       # plan usage (percent) from which further work is paid from usage credits
RESET_TIP = (" If this plan was given a free limit reset, using it refills the limit without "
             "spending credits: Settings > Usage > Limit resets in Claude on the web, the desktop "
             "app or the mobile app (it cannot be used from inside Claude Code).")
# An override must be the whole message, so text that merely quotes it, such as a pasted log or
# another agent's report, never lifts the guard. The command always works. The phrase is ordinary
# English that can be typed in answer to something else, so it works only once switched on.
OVERRIDE_COMMAND = "/cc-reserve-usage-credits:override"
OVERRIDE_TYPED = re.compile(r"\s*" + re.escape(OVERRIDE_COMMAND) + r"\s*", re.I)
OVERRIDE_PHRASE = re.compile(r"\s*continue anyway[.!]?\s*", re.I)
OVERRIDE_MAX_SECS = 8 * 86400  # an override never outlives a weekly window
SAVE_STATE_TOOLS = {"Write", "Edit", "NotebookEdit"}
# Looking at files stays allowed while blocked, so a session can finish checking what it already
# did before it reports. Shell commands (tests included) do not: they can start anything.
READ_TOOLS = {"Read", "Grep", "Glob", "LS", "NotebookRead"}
STILL_ALLOWED = ("Reading files (Read, Grep, Glob) and saving state (Write, Edit, a plain git add "
                 "or commit) are still allowed; other shell commands, tests included, are not")
# The one tool whose result is trusted as a usage reading: the desktop app's own. A tool that
# merely has a similar name (any MCP server can pick one) is not.
GET_USAGE_TOOLS = {"mcp__ccd_session_mgmt__get_usage"}
# A commit message written as a literal here-document (quoted delimiter, so nothing in it expands).
HEREDOC_MESSAGE = re.compile(r"\"\$\(cat <<'(\w+)'\n(?:.*\n)*?\1\n[ \t]*\)\"")
SAVE_STATE_GIT = ("add", "commit", "status", "diff")
SOURCES = (("app", "get_usage tool"), ("sl", "status line"))
WINDOW_KEYS = {"Claude Code login": "windows", "get_usage tool": "app_windows", "status line": "sl_windows"}


def load_json(path):
    try:
        with open(path) as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def private(path, mode):
    try:
        os.chmod(path, mode)                        # plan ids and spend are nobody else's business
    except OSError:
        pass


def save_json(path, data):
    os.makedirs(STATE, mode=0o700, exist_ok=True)
    private(STATE, 0o700)
    tmp = f"{path}.{os.getpid()}.tmp"
    try:
        with open(tmp, "w") as f:
            json.dump(data, f)
        private(tmp, 0o600)
        for attempt in range(4):  # on Windows the swap fails while another process reads the file
            try:
                os.replace(tmp, path)
                break
            except PermissionError:
                if attempt == 3:
                    raise
                time.sleep(0.05)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def number(raw, lo, hi):
    """`raw` as a float within [lo, hi], or None (also for True/False and unreadable text)."""
    if isinstance(raw, bool) or raw is None:
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    return value if lo <= value <= hi else None


def setting(name, default, lo, hi):
    """A saved number: env CC_RESERVE_USAGE_CREDITS_<NAME> wins, then config.json, then `default`.
    A value that is unreadable or out of range is ignored, never an error."""
    for raw in (os.environ.get("CC_RESERVE_USAGE_CREDITS_" + name.upper()), load_json(CONFIG).get(name)):
        value = number(raw, lo, hi)
        if value is not None:
            return value
    return default


WARN = setting("warn", 90.0, 1, 100)
STOP = setting("stop", 97.0, 1, 100)
if WARN >= STOP:   # only environment values can give this pair (`set` refuses it): no separate wind-down
    WARN = STOP
MAX_ALLOWANCE = 1e9


def credit_allowance():
    """Usage credits one chat may spend after an override, or None for no cap. "off" in the
    environment switches a saved allowance off."""
    if os.environ.get("CC_RESERVE_USAGE_CREDITS_ALLOWANCE", "").strip().lower() == "off":
        return None
    return setting("allowance", None, 0, MAX_ALLOWANCE)


def phrase_on():
    """True when the typed phrase also counts as an override: env CC_RESERVE_USAGE_CREDITS_PHRASE
    (on/off) wins, then config.json. Off unless it says on."""
    raw = os.environ.get("CC_RESERVE_USAGE_CREDITS_PHRASE", "").strip().lower()
    if raw in ("on", "off"):
        return raw == "on"
    return load_json(CONFIG).get("phrase") is True


def is_override(prompt):
    prompt = str(prompt or "")
    return bool(OVERRIDE_TYPED.fullmatch(prompt) or (phrase_on() and OVERRIDE_PHRASE.fullmatch(prompt)))


def how_to_override():
    return OVERRIDE_COMMAND + (' or "continue anyway"' if phrase_on() else "")


def part(cache, key):
    """cache[key] as a dict, replacing anything else found there (a damaged file heals itself)."""
    if not isinstance(cache.get(key), dict):
        cache[key] = {}
    return cache[key]


WINDOWS = os.name == "nt"
_BASE = {}       # the cache as this process last read or wrote it
_FIELDS = []     # names of the fields the usage address last returned with a value
MISSING = object()


def load_cache():
    global _BASE
    cache = load_json(CACHE)
    _BASE = copy.deepcopy(cache)
    return cache


def merge(mine, base, disk):
    """Bring into `mine`, in place, what another process changed on disk since `base` was read,
    wherever this process did not change the same entry itself."""
    for key in set(mine) | set(base) | set(disk):
        m, b, d = mine.get(key, MISSING), base.get(key, MISSING), disk.get(key, MISSING)
        if isinstance(m, dict) and isinstance(d, dict):
            merge(m, b if isinstance(b, dict) else {}, d)
        elif m == b and d != b:
            if d is MISSING:
                mine.pop(key, None)
            else:
                mine[key] = d


def take_lock():
    """Create the cache's lock file; returns its path, or None when it cannot be had within a
    second (the write then goes ahead unlocked). A lock older than 5 seconds is a leftover."""
    path = CACHE + ".lock"
    deadline = time.time() + 1.0
    while True:
        try:
            os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            return path
        except FileExistsError:
            try:
                if time.time() - os.path.getmtime(path) > 5:
                    os.remove(path)
                    continue
            except OSError:
                pass
            if time.time() > deadline:
                return None
            time.sleep(0.01)
        except PermissionError:
            # Windows refuses to create a file while the last holder's delete of it is still
            # settling. That is a held lock, not a folder that cannot be written: wait for it.
            if not WINDOWS or time.time() > deadline:
                return None
            time.sleep(0.01)
        except OSError:
            return None


def save_cache(c):
    """Write the cache. Hooks and the status line run as separate processes and all write this
    file, so the write re-reads it under a lock and keeps what the others changed."""
    global _BASE
    now = time.time()
    num = (int, float)
    for key, keep in (("warned", lambda v: isinstance(v, num) and now - v < KEEP_SECS),
                      ("overrides", lambda v: override_until(v) > now),
                      ("costs", lambda v: isinstance(v, list) and len(v) == 2
                       and isinstance(v[1], num) and now - v[1] < KEEP_SECS)):
        section = part(c, key)
        for k in [k for k, v in section.items() if not keep(v)]:
            del section[k]
    os.makedirs(STATE, exist_ok=True)
    held = take_lock()
    try:
        merge(c, _BASE, load_json(CACHE))
        save_json(CACHE, c)
        _BASE = copy.deepcopy(c)
    finally:
        if held:
            try:
                os.remove(held)
            except OSError:
                pass


def override_until(entry):
    """When an override ends (epoch seconds); 0 for anything unreadable. An entry is a record
    {"until": ...}; a bare number, written by an earlier version, still counts."""
    if isinstance(entry, dict):
        entry = entry.get("until")
    return entry if isinstance(entry, (int, float)) and not isinstance(entry, bool) else 0


def login_source_on():
    """True only when the user turned the login source on (env beats the saved setting)."""
    env = os.environ.get("CC_RESERVE_USAGE_CREDITS_LOGIN_SOURCE", "").lower()
    if env in ("on", "off"):
        return env == "on"
    return load_json(CONFIG).get("login_source") is True


class NoLogin(RuntimeError):
    """No usable stored login. Its text is one of two fixed phrases, never anything read."""


class OtherPlan(Exception):
    """The stored login belongs to a different plan than this session."""


def desktop_session():
    return os.environ.get("CLAUDE_CODE_ENTRYPOINT") == "claude-desktop"


def desktop_without_plan():
    """True for a desktop-app session that was not told its plan."""
    return desktop_session() and not os.environ.get("CLAUDE_CODE_ORGANIZATION_UUID")


PLAN_SEEN_SECS = 7 * 86400     # how long a plan seen on the other side is still compared
PLAN_NOTE_SECS = 86400         # how often a session is told the two plans differ


def cli_login_plan(timeout=5):
    """(plan id, plan type) of the login the command-line tool has stored, or (None, None).
    Claude Code is asked (`claude auth status`), so this script does not open the login; of
    the answer only the plan's id and type are kept."""
    import shutil
    claude = shutil.which("claude")
    if not claude:
        return None, None
    try:
        told = json.loads(subprocess.run([claude, "auth", "status", "--json"], capture_output=True,
                                         text=True, timeout=timeout).stdout)
    except Exception:
        return None, None
    if not isinstance(told, dict) or not (told.get("storedClaudeAiLogin") or told.get("loggedIn")):
        return None, None
    org = told.get("storedLoginOrganizationUuid") or told.get("orgId")
    kind = told.get("subscriptionType")
    return (str(org) if org else None), (str(kind) if kind else None)


def seen(cache, key):
    """A [plan id, plan type, when] entry of the cache, if it is recent enough to compare."""
    entry = cache.get(key)
    if isinstance(entry, list) and len(entry) == 3 and entry[0] and isinstance(entry[2], (int, float)) \
            and time.time() - entry[2] < PLAN_SEEN_SECS:
        return entry
    return None


def desktop_plan(cache):
    """The desktop app's plan: this session's, in a desktop session; else the one a desktop
    session last recorded."""
    org = os.environ.get("CLAUDE_CODE_ORGANIZATION_UUID")
    if desktop_session() and org:
        return [org, None, time.time()]
    return seen(cache, "desktop_plan")


def note_desktop_plan(cache):
    """In a desktop session, record its plan (at most hourly) for terminal sessions to compare."""
    org = os.environ.get("CLAUDE_CODE_ORGANIZATION_UUID")
    old = seen(cache, "desktop_plan")
    if desktop_session() and org and not (old and old[0] == org and time.time() - old[2] < 3600):
        cache["desktop_plan"] = [org, None, time.time()]
        save_cache(cache)


def plans_differ(cache):
    """True when both plans are known (the terminal login's as last checked) and they differ."""
    desk, cli = desktop_plan(cache), seen(cache, "cli_plan")
    return bool(desk and cli and desk[0] != cli[0])


def plan_report(cache):
    """(exit code, lines) comparing the terminal login's plan with the desktop app's.
    0 the same, 2 different, 1 not known. No plan id is printed."""
    org, kind = cli_login_plan()
    if org:
        cache["cli_plan"] = [org, kind, time.time()]
        save_cache(cache)
    desk = desktop_plan(cache)
    a = f" ({kind} plan)" if kind else ""
    if not org:
        return 1, ["Plans: could not tell which plan the terminal's Claude Code login is on "
                   "(`claude auth status` gave no answer, or there is no stored login)."]
    if not desk:
        return 1, [f"Plans: the terminal's Claude Code login{a} is known, the desktop app's plan is not "
                   "yet. It is recorded the first time a desktop session uses a tool with this "
                   "plugin on; run this again after that."]
    if desk[0] == org:
        return 0, [f"Plans: the terminal's Claude Code login and the desktop app are on the same plan{a}."]
    age = time.time() - desk[2]
    when = "" if desktop_session() else f", as last seen {int(age // 3600)}h {int(age % 3600 // 60)}m ago"
    return 2, [f"Plans differ: the terminal's Claude Code login{a} is on a different plan than the "
               f"desktop app{when}.",
               "  Usage in terminal sessions counts against that other plan's limits and usage credits, "
               "not the ones the desktop app shows. The guard keeps a separate reading for each.",
               "  To put the terminal on the desktop app's plan, run /login in a terminal session."]


def cmd_plans():
    code, lines = plan_report(load_cache())
    print("\n".join(lines))
    return code


CLI_PLAN_SECS = 3600           # how often a terminal session asks Claude Code which plan it is on


def terminal_plan(cache):
    """The plan id of the terminal's stored login, or None. Claude Code is asked at most once
    an hour; an answer of 'not known' is kept for the hour too, so a hook never asks twice."""
    entry = cache.get("cli_plan")
    if not (isinstance(entry, list) and len(entry) == 3 and isinstance(entry[2], (int, float))
            and 0 <= time.time() - entry[2] < CLI_PLAN_SECS):
        org, kind = cli_login_plan()
        entry = cache["cli_plan"] = [org, kind, time.time()]
        try:
            save_cache(cache)
        except OSError:
            pass
    return entry[0] or None


def session_org(cache):
    """Which plan this session is on: the id the app sets; in a terminal the stored login's
    (from the login source while it is on, else as Claude Code reports it), else 'cli';
    'desktop' for a desktop session that was not told its plan. A terminal session and a desktop
    session on the same plan therefore share one record, and one reading."""
    if desktop_without_plan():
        return "desktop"
    org = os.environ.get("CLAUDE_CODE_ORGANIZATION_UUID")
    if org:
        return str(org)
    if login_source_on() and cache.get("cli_org"):
        return str(cache["cli_org"])
    return str(terminal_plan(cache) or "cli")


def record(cache):
    """This session's plan record inside the cache (created on first use)."""
    return part(part(cache, "orgs"), session_org(cache))


def read_login():
    """The login Claude Code stored on this machine (a dict with accessToken, expiresAt and
    maybe organizationUuid). macOS keeps it in the Keychain; Linux and Windows, and macOS when
    the Keychain refused the write, keep it in .credentials.json in the Claude config folder.
    With CLAUDE_CONFIG_DIR set, Claude Code keys its Keychain entry to that folder, so the
    default entry would be some other login: only the file is read then."""
    raw = ""
    if sys.platform == "darwin" and not os.environ.get("CLAUDE_CONFIG_DIR"):
        raw = subprocess.run(
            ["security", "find-generic-password", "-s", "Claude Code-credentials", "-w"],
            capture_output=True, text=True, timeout=5,
        ).stdout
    if not raw.strip():
        path = os.path.join(BASE, ".credentials.json")
        if not os.path.exists(path):
            raise NoLogin("no stored login")
        with open(path) as f:
            raw = f.read()
    return json.loads(raw)["claudeAiOauth"]


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """Refuse every redirect, so the login can only ever reach USAGE_URL's own host."""
    def redirect_request(self, *args, **kwargs):
        return None


def open_url(req):
    return urllib.request.build_opener(NoRedirect()).open(req, timeout=8)


def fetch_windows(cache):
    """Plan windows from the login source, as [(label, percent, resets)]. Raises on any problem.
    The token is sent to USAGE_URL only and is never returned, printed or stored."""
    if desktop_without_plan():
        raise OtherPlan()  # the stored login is the command-line tool's, maybe another plan
    oauth = read_login()
    login_org = oauth.get("organizationUuid")
    want = os.environ.get("CLAUDE_CODE_ORGANIZATION_UUID")
    if want and login_org and want != login_org:
        raise OtherPlan()
    if login_org and not want:
        cache["cli_org"] = login_org
    if oauth.get("expiresAt", 0) / 1000 < time.time():
        raise NoLogin("stored login expired")
    req = urllib.request.Request(
        USAGE_URL,
        headers={"Authorization": f"Bearer {oauth['accessToken']}",
                 "anthropic-beta": "oauth-2025-04-20"},
    )
    with open_url(req) as r:
        data = json.load(r)
    global _FIELDS
    _FIELDS = sorted(k for k, v in data.items() if v is not None) if isinstance(data, dict) else []
    windows = plan_windows(data)
    if fullest(windows) is None:
        raise ValueError("no usage window in response")
    store_spend(cache, plan_spend(data))
    return windows


def plan_windows(data):
    """(label, percent, resets) for the 5-hour and weekly windows in a usage object: the login
    source's response or the status line's rate_limits. Other entries (extra usage, spend limits,
    credits) are not plan limits."""
    windows = []
    for key, w in (data or {}).items():
        if not isinstance(w, dict) or not (key == "five_hour" or key.startswith("seven_day")):
            continue
        pct = number(w.get("utilization", w.get("used_percentage")), 0, 1e6)
        if pct is not None:
            label = "5-hour" if key == "five_hour" else \
                "Weekly (" + (key[len("seven_day_"):].replace("_", " ") or "all models") + ")"
            windows.append((label, pct, w.get("resets_at")))
    # Model-only weekly limits (for example a Fable-only one) can appear just in "limits".
    limits = (data or {}).get("limits")
    for item in limits if isinstance(limits, list) else []:
        try:
            model = item["scope"]["model"]["display_name"]
            window = (f"Weekly ({model})", number(item["percent"], 0, 1e6), item.get("resets_at"))
        except (KeyError, TypeError, ValueError):
            continue
        if model and window[1] is not None and item.get("group") == "weekly" and window[0] not in [w[0] for w in windows]:
            windows.append(window)
    return windows


def money(obj):
    """An amount from {"amount_minor": 1234, "exponent": 2} (12.34), or None."""
    try:
        return obj["amount_minor"] / 10 ** obj["exponent"]
    except (KeyError, TypeError, ValueError, ZeroDivisionError, OverflowError):
        return None


def plan_spend(data):
    """Usage-credit spend in a login-source response, or None when it reports none."""
    spend = (data or {}).get("spend")
    if not isinstance(spend, dict):
        return None
    used = spend.get("used") if isinstance(spend.get("used"), dict) else {}
    return {"enabled": spend.get("enabled") is True, "spent": money(used),
            "limit": money(spend.get("limit")), "currency": used.get("currency")}


def app_spend(obj):
    """Usage-credit spend in a get_usage tool response, however it is wrapped, or None."""
    if isinstance(obj, str):
        try:
            return app_spend(json.loads(obj))
        except Exception:
            return None
    if isinstance(obj, dict):
        extra = obj.get("extraUsage")
        if isinstance(extra, dict):
            return {"enabled": extra.get("enabled") is True,
                    "spent": number(extra.get("spent"), 0, MAX_ALLOWANCE),
                    "limit": number(extra.get("monthlyLimit"), 0, MAX_ALLOWANCE),
                    "currency": extra.get("currency")}
        obj = list(obj.values())
    if isinstance(obj, list):
        for value in obj:
            found = app_spend(value)
            if found:
                return found
    return None


def store_spend(cache, spend):
    """Remember the plan's usage-credit spend for this session's plan."""
    if spend:
        record(cache)["spend"] = dict(spend, at=time.time())


def fullest(windows):
    """The (label, percent, resets) window with the highest percent among those not yet reset."""
    live = [w for w in windows if not reset_passed(w[2])]
    return max(live, key=lambda w: w[1]) if live else None


def app_windows(obj):
    """Every plan window in a get_usage tool response, however it is wrapped."""
    if isinstance(obj, str):
        try:
            return app_windows(json.loads(obj))
        except Exception:
            return []
    if isinstance(obj, dict):
        if obj.get("label") and "percentUsed" in obj:
            pct = number(obj["percentUsed"], 0, 1e6)
            return [(str(obj["label"]), pct, obj.get("resetsAt"))] if pct is not None else []
        obj = list(obj.values())
    if isinstance(obj, list):
        return [w for v in obj for w in app_windows(v)]
    return []


def is_five_hour(label):
    return "5-hour" in str(label)


def slow_moving(windows):
    """True only with proof that a reading is weekly windows alone: each is labelled weekly, none
    is the 5-hour one, and each resets more than SLOW_MIN_RESET_SECS from now."""
    def weekly_and_far(w):
        ts = reset_ts(w[2])
        return "week" in str(w[0]).lower() and not is_five_hour(w[0]) \
            and ts is not None and ts - time.time() > SLOW_MIN_RESET_SECS
    return bool(windows) and all(weekly_and_far(w) for w in windows)


def limit_name(label):
    """'5-hour plan limit' or e.g. 'Weekly (all models) plan limit'."""
    return "5-hour plan limit" if is_five_hour(label) or not label else f"{label} plan limit"


def store_reading(cache, prefix, windows):
    """Record the fullest of `windows` as source `prefix`'s reading for this session's plan."""
    hit = fullest(windows)
    if not hit:
        return False
    record(cache).update({
        f"{prefix}_label": hit[0], f"{prefix}_pct": hit[1], f"{prefix}_resets": hit[2],
        f"{prefix}_at": time.time(), f"{prefix}_slow": slow_moving(windows),
        f"{prefix}_windows": [list(w) for w in windows]})
    save_cache(cache)
    return True


def current_figure(cache):
    """Fullest window for this session's plan: (percent, resets, label, source name), or four
    Nones. The login source wins while it is on and working; otherwise the newer of the status
    line and get_usage readings."""
    now = time.time()
    rec = record(cache)
    if login_source_on():
        if now - rec.get("fetched", 0) >= FETCH_SECS:
            rec["fetched"] = now
            save_cache(cache)
            try:
                windows = fetch_windows(cache)
                label, pct, resets = fullest(windows)
                rec = record(cache)  # the first fetch can name the command-line plan
                rec.update(pct=pct, resets_at=resets, label=label, error=None,
                           windows=[list(w) for w in windows])
            except Exception as e:  # cache the failure too, so a broken source is not hammered
                rec.update(pct=None, resets_at=None, label=None, windows=None,
                           error=f"{type(e).__name__} {getattr(e, 'code', '')}".strip())
            rec["fetched"] = now
            save_cache(cache)
        # A reading whose window has already reset says nothing about the new window.
        if rec.get("pct") is not None and not reset_passed(rec.get("resets_at")):
            return rec["pct"], rec.get("resets_at"), rec.get("label"), "Claude Code login"
    best = None
    for prefix, name in SOURCES:
        pct, at = rec.get(f"{prefix}_pct"), rec.get(f"{prefix}_at", 0)
        slow = rec.get(f"{prefix}_slow") is True and (pct or 0) < NEAR
        if pct is None or now - at >= (SLOW_FIGURE_SECS if slow else FIGURE_SECS) \
                or reset_passed(rec.get(f"{prefix}_resets")):
            continue
        if best is None or at > best[0]:
            best = (at, pct, rec.get(f"{prefix}_resets"), rec.get(f"{prefix}_label"), name)
    return best[1:] if best else (None, None, None, None)


def reset_ts(resets):
    """Epoch seconds from a reset time (ISO text or epoch seconds), or None if unreadable."""
    if isinstance(resets, bool) or resets is None:
        return None
    try:
        ts = float(resets)
        return ts / 1000 if ts > 1e11 else ts  # a value that large is milliseconds
    except (TypeError, ValueError):
        pass
    try:
        from datetime import datetime
        text = re.sub(r"\.\d+", "", str(resets).strip()).replace("Z", "+00:00")
        return datetime.fromisoformat(text).timestamp()
    except Exception:
        return None


def reset_passed(resets):
    ts = reset_ts(resets)
    return ts is not None and ts <= time.time()


def come_back(resets):
    """' The limit resets at about 05:30. ...' in local time (with the day when it is more
    than 12 hours away), or ''."""
    ts = reset_ts(resets)
    if ts is None:
        return ""
    fmt = "%H:%M" if ts - time.time() < 12 * 3600 else "%a %d %b %H:%M"
    return (f' The limit resets at about {time.strftime(fmt, time.localtime(ts + 60))}. After that, '
            'send any message in this chat to carry on.')


def session_id(hook):
    return str(hook.get("session_id", "?"))


def overridden(cache, hook):
    """True while this chat has an override from the override phrase."""
    return time.time() < override_until(part(cache, "overrides").get(session_id(hook)))


def fresh(at):
    return isinstance(at, (int, float)) and not isinstance(at, bool) and time.time() - at < SPEND_SECS


def session_cost(cache, sid):
    """The session's running cost as the status line reported it in the last SPEND_SECS, or None."""
    entry = part(cache, "costs").get(sid)
    if isinstance(entry, list) and len(entry) == 2 and fresh(entry[1]):
        return number(entry[0], 0, MAX_ALLOWANCE)
    return None


def plan_spent(cache):
    """The plan's usage-credit spend as a source reported it in the last SPEND_SECS, or None."""
    spend = record(cache).get("spend")
    if isinstance(spend, dict) and fresh(spend.get("at")):
        return number(spend.get("spent"), 0, MAX_ALLOWANCE)
    return None


def credits_used(cache, hook, pct):
    """(amount, what it measures) of usage credits this chat has spent since its override, or
    (None, None) when no current figure reports spend. Each call adds the rise since the last
    one, taken from the session cost when there is one, else from the plan's credit spend; a
    figure that went down (a new month, /clear) just becomes the new starting point. The session
    cost also covers work the plan still pays for, so its rises count only once the plan reads
    as used up."""
    entry = part(cache, "overrides").get(session_id(hook))
    if not isinstance(entry, dict):
        return None, None
    basis, changed = None, False
    for key, now_value, name in (
            ("cost", session_cost(cache, session_id(hook)), "this session's cost, estimated at API prices"),
            ("spent", plan_spent(cache), "usage credits spent by every session on this plan")):
        if now_value is None:
            continue
        last = number(entry.get(key), 0, MAX_ALLOWANCE)
        if basis is None:
            basis = name
            covered = key == "cost" and pct is not None and pct < CREDITS_FROM
            if last is not None and now_value > last and not covered:
                entry["used"] = (number(entry.get("used"), 0, MAX_ALLOWANCE) or 0.0) + now_value - last
        if last != now_value:
            entry[key] = now_value
            changed = True
    if changed:
        save_cache(cache)
    if basis is None:
        return None, None
    return number(entry.get("used"), 0, MAX_ALLOWANCE) or 0.0, basis


def last_reading(rec):
    for key in ("pct", "app_pct", "sl_pct"):
        if rec.get(key) is not None:
            return rec[key]
    return 0


def nudge_due(cache, hook):
    """True at most once per interval per session; records the nudge."""
    interval = NUDGE_SECS_NEAR if last_reading(record(cache)) >= NEAR else NUDGE_SECS
    sid = session_id(hook)
    warned = part(cache, "warned")
    if time.time() - warned.get(sid, 0) < interval:
        return False
    warned[sid] = time.time()
    save_cache(cache)
    return True


def same_or_inside(path, root):
    path, root = os.path.normcase(os.path.realpath(path)), os.path.normcase(os.path.realpath(root))
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


def guards_own_file(hook):
    """True when a file tool targets this guard's own state, settings or code. While a chat is
    blocked those writes are the only way left to switch the guard off, so they are not
    'saving state'."""
    tool_input = hook.get("tool_input")
    target = tool_input.get("file_path") or tool_input.get("notebook_path") if isinstance(tool_input, dict) else None
    if not isinstance(target, str) or not target:
        return True                                  # no readable target: do not wave it through
    target = os.path.join(str(hook.get("cwd") or os.getcwd()), os.path.expanduser(target))
    here = os.path.dirname(os.path.abspath(__file__))
    # Any project's .claude/settings files too: they can switch plugins and hooks off.
    folder, name = os.path.split(os.path.normpath(target))
    if os.path.basename(folder) == ".claude" and name in ("settings.json", "settings.local.json"):
        return True
    roots = [STATE, os.path.join(BASE, "settings.json"), os.path.join(BASE, "settings.local.json")]
    if os.path.basename(here) == "scripts":          # the plugin's own folder, not the stable copy's
        roots.append(os.path.dirname(here))
    return any(same_or_inside(target, root) for root in roots)


def plain_git(command):
    """True for git add/commit/status/diff commands joined by && (an optional cd first): no other
    command, pipe, redirect, substitution or --output. Quoted text may hold ; or &."""
    command = HEREDOC_MESSAGE.sub('"message"', str(command))
    if re.search(r"[$`\n\r]", command):
        return False
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        tokens = list(lexer)
    except ValueError:
        return False
    segments, git_seen = [[]], False
    for token in tokens:
        if token in ("&&", ";"):
            segments.append([])
        else:
            segments[-1].append(token)
    for i, seg in enumerate(segments):
        if any(set(t) <= set("();<>|&") for t in seg) or any(t.startswith("--output") for t in seg):
            return False
        if i == 0 and len(segments) > 1 and len(seg) == 2 and seg[0] == "cd":
            continue
        rest = seg[3:] if seg[1:2] == ["-C"] and len(seg) > 3 else seg[1:]
        if seg[:1] != ["git"] or rest[:1] == [] or rest[0] not in SAVE_STATE_GIT:
            return False
        git_seen = True
    return git_seen


def allowed_while_blocked(hook):
    """Looking at files, saving state and the usage tool; nothing that starts new work."""
    tool = str(hook.get("tool_name") or "")
    if tool in READ_TOOLS:
        return True
    if tool in SAVE_STATE_TOOLS:
        return not guards_own_file(hook)
    if tool in GET_USAGE_TOOLS:
        return True
    if tool == "Bash":
        tool_input = hook.get("tool_input")
        return plain_git(tool_input.get("command", "") if isinstance(tool_input, dict) else "")
    return False


def until(resets):
    """'2h 12m' or '3d 10h' from a reset time, or '' if it cannot be read."""
    ts = reset_ts(resets)
    if ts is None or ts <= time.time():
        return ""
    secs = ts - time.time()
    if secs >= 86400:
        return f"{int(secs // 86400)}d {int(secs % 86400 // 3600)}h"
    return f"{int(secs // 3600)}h {int(secs % 3600 // 60)}m"


def emit(obj):
    print(json.dumps(obj))
    sys.exit(0)


def context(event, text):
    emit({"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}})


def no_figure(cache, hook, event):
    """With no reading: a desktop session is asked to call its get_usage tool; anywhere else the
    user is told, at most once a day, that no usage source is set up."""
    if event != "PostToolUse":
        return
    if desktop_session():
        if nudge_due(cache, hook):
            context("PostToolUse", (
                "cc-reserve-usage-credits: there is no current plan usage figure. If you have a get_usage "
                "tool, call it once now, then carry on with the task at full scope; if you do "
                "not have one, carry on and do not guess a figure. Until a reading shows "
                f"{WARN:.0f}% or more, usage is not a reason to shorten, defer or skip anything."))
        return
    if time.time() - cache.get("hint_at", 0) >= HINT_SECS:
        cache["hint_at"] = time.time()
        save_cache(cache)
        context("PostToolUse", (
            "cc-reserve-usage-credits: no usage source is set up, so the guard is not watching this plan's "
            "limits. Carry on with the task at full scope. In your next reply to the user, add "
            "one line saying that /cc-reserve-usage-credits:setup turns a source on."))


def override_end(cache, source, resets):
    """When an override typed now ends: once every window that is at or above the stop percent
    has reset, so a full weekly limit does not block the chat again an hour later. With none
    that full, the fullest window's reset; with no reading, five hours."""
    windows = record(cache).get(WINDOW_KEYS.get(source, ""))
    ends = [reset_ts(w[2]) for w in windows if isinstance(w, list) and len(w) == 3
            and (number(w[1], 0, 1e6) or 0) >= STOP] if isinstance(windows, list) else []
    ends = [e for e in ends if e and e > time.time()]
    return max(ends) if ends else reset_ts(resets) or time.time() + 5 * 3600


def hook_main():
    if os.environ.get("CC_RESERVE_USAGE_CREDITS", "").lower() == "off" or os.path.exists(OFF_FILE):
        return
    try:
        hook = json.load(sys.stdin)
    except Exception:
        return
    if not isinstance(hook, dict):
        return
    event = hook.get("hook_event_name")
    cache = load_cache()

    if event == "PostToolUse" and str(hook.get("tool_name", "")) in GET_USAGE_TOOLS:
        store_spend(cache, app_spend(hook.get("tool_response")))
        store_reading(cache, "app", app_windows(hook.get("tool_response")))

    note_desktop_plan(cache)
    pct, resets, label, source = current_figure(cache)
    name = limit_name(label)

    if event == "PostToolUse" and (pct is None or pct < WARN) and plans_differ(cache) \
            and time.time() - cache.get("plan_note_at", 0) >= PLAN_NOTE_SECS:
        cache["plan_note_at"] = time.time()
        save_cache(cache)
        if plan_report(cache)[0] == 2:      # ask Claude Code again: a /login may have fixed it
            context("PostToolUse", (
                "cc-reserve-usage-credits: the terminal's Claude Code login is on a different plan "
                "than the desktop app. Usage in terminal sessions counts against that other plan's "
                "limits and usage credits. Carry on with the task at full scope, and in your next "
                "reply to the user add one line saying so and that /login in a terminal session "
                "switches the terminal's plan."))

    if event == "UserPromptSubmit" and is_override(hook.get("prompt")):
        sid = session_id(hook)
        part(cache, "overrides")[sid] = {
            "until": min(override_end(cache, source, resets), time.time() + OVERRIDE_MAX_SECS),
            "cost": session_cost(cache, sid), "spent": plan_spent(cache)}
        save_cache(cache)
        accepted = ("cc-reserve-usage-credits: override accepted for this chat only, until every usage "
                    "limit that is full now has reset. Work past the limit here may draw on usage credits."
                    + allowance_terms(cache))
        # systemMessage is shown to the person by Claude Code itself, so the confirmation does not
        # depend on the model repeating it; the note still tells the model what changed.
        emit({"systemMessage": accepted,
              "hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": (
                  accepted + " Your reply must begin with one line telling the user the override "
                  "was accepted and that work may now use usage credits; then carry on.")}})
    if overridden(cache, hook):
        spent_out = allowance_check(cache, hook, event, pct)
        if not spent_out:
            return
        if event == "PreToolUse" and not allowed_while_blocked(hook):
            emit({"continue": False, "stopReason": spent_out,
                  "hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                         "permissionDecisionReason": spent_out}})
        if event == "UserPromptSubmit":
            context("UserPromptSubmit", spent_out)
        return

    if pct is None:
        no_figure(cache, hook, event)
        return
    when = f" (resets in {until(resets)})" if until(resets) else ""

    if event == "PreToolUse" and pct >= STOP and not allowed_while_blocked(hook):
        msg = (f"cc-reserve-usage-credits: {name} at {pct:.0f}%{when}. New work is blocked so this "
               f"session does not run past the limit and into usage credits. {STILL_ALLOWED}. "
               "Finish checking what is already done, save it, report where things stand, and "
               f"stop.{come_back(resets)} To override in this chat only, type "
               f"{how_to_override()}."
               + RESET_TIP)
        emit({
            "continue": False,
            "stopReason": msg,
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": msg,
            },
        })

    if event == "PostToolUse" and pct >= STOP:
        # Past the stop percent the wind-down note below would say "run shell commands now",
        # against the block. A blocked session that reads a file is told the block still holds.
        if nudge_due(cache, hook):
            context("PostToolUse", (
                f"cc-reserve-usage-credits: {name} at {pct:.0f}%{when}; new work is still blocked. "
                f"{STILL_ALLOWED}. Do not try a shell command and do not use the reading tools to do "
                "new work in its place. Check what is already done, save it, report where things "
                f"stand and what you could not check, and end the turn.{come_back(resets)}"))
        return

    if event == "PostToolUse" and pct >= WARN and nudge_due(cache, hook):
        context("PostToolUse", (
            f"cc-reserve-usage-credits: {name} at {pct:.0f}%{when}. Wind down: start no new step, but "
            "finish the one you are on and run the checks that settle the work already done. A "
            "read or a command is cheap; do not skip one or report something unverified because "
            "of usage. Run tests and other shell commands now: they are blocked at "
            f"{STOP:.0f}%, where only reading files and saving state stay allowed. Then commit or "
            "write state to a file, report where things stand, and end the turn."))

    if event == "UserPromptSubmit" and pct >= STOP:
        context("UserPromptSubmit", (
            f"cc-reserve-usage-credits: {name} at {pct:.0f}%{when}; new work is blocked. Do not start "
            f"new work. {STILL_ALLOWED}. Answer briefly, and tell the user:{come_back(resets)} To override in this "
            f"chat only, they can type {how_to_override()}." + RESET_TIP))


def amount(value, currency=None):
    return f"{value:.2f}" + (f" {currency}" if currency else "")


def allowance_terms(cache):
    """What the override message says about usage credits in this chat."""
    spend = record(cache).get("spend")
    off = " Usage credits are switched off for this plan, so at 100% the session waits for the " \
          "reset instead." if isinstance(spend, dict) and spend.get("enabled") is False else ""
    allowance = credit_allowance()
    if allowance is None:
        return off
    return (f"{off} This chat's credit allowance is {amount(allowance)}: once that much is spent, "
            "new work is blocked again. If nothing here reports credit spend, the allowance "
            "cannot be measured and does not apply.")


def allowance_check(cache, hook, event, pct):
    """For a chat with an override: '' while it may keep working, else the message that blocks
    it because its credit allowance is spent. Near the allowance it is told once to finish."""
    allowance = credit_allowance()
    if allowance is None:
        return ""
    used, basis = credits_used(cache, hook, pct)
    if used is None:
        if event == "PostToolUse" and desktop_session() and nudge_due(cache, hook):
            context("PostToolUse", (
                "cc-reserve-usage-credits: this chat has a credit allowance but no current figure for "
                "credit spend. If you have a get_usage tool, call it once now, then carry on."))
        return ""
    entry = part(cache, "overrides")[session_id(hook)]
    if used > 0 and used >= allowance:
        return (f"cc-reserve-usage-credits: this chat has used its credit allowance ({amount(used)} of "
                f"{amount(allowance)}, measured as {basis}). New work is blocked. {STILL_ALLOWED}. "
                "Save what is unsaved, report, and stop. To allow the same amount again in this chat, the user can type "
                f"{how_to_override()}.")
    if event == "PostToolUse" and used > 0 and used >= allowance * ALLOWANCE_NEAR and not entry.get("told"):
        entry["told"] = True
        save_cache(cache)
        context("PostToolUse", (
            f"cc-reserve-usage-credits: {amount(used)} of this chat's {amount(allowance)} credit allowance "
            f"is spent (measured as {basis}). Finish the step you are on, save state and report; "
            "new work is blocked once the allowance is spent."))
    return ""


def when_text(resets):
    """' (resets Thu 03 Dec 09:00, in 1d 6h)' in local time, or ''."""
    ts = reset_ts(resets)
    if ts is None or not until(resets):
        return ""
    return f" (resets {time.strftime('%a %d %b %H:%M', time.localtime(ts))}, in {until(resets)})"


def describe(windows):
    return [f"  {label}: {pct:.0f}%{when_text(resets)}" for label, pct, resets in windows]


def describe_spend(spend):
    """One line on the plan's usage credits, or '' when no source reported them."""
    if not isinstance(spend, dict):
        return ""
    if not spend.get("enabled"):
        return "Usage credits: off for this plan (at 100% sessions wait for the reset)"
    spent, limit, cur = spend.get("spent"), spend.get("limit"), spend.get("currency")
    return "Usage credits: on" + (f", {amount(spent, cur)} spent" if spent is not None else "") \
        + (f" of a {amount(limit, cur)} limit" if limit is not None else "") \
        + ("" if fresh(spend.get("at")) else " (an old figure; it is not used for the allowance)")


def cmd_status():
    cache = load_cache()
    print(f"State folder: {STATE}")
    print(f"Plan record: {session_org(cache)}")
    print(f"Thresholds: wind down at {WARN:.0f}%, block new work at {STOP:.0f}%"
          + (" (the wind-down percent is not below the stop percent, so there is no separate "
             "wind-down)" if WARN >= STOP else ""))
    allowance = credit_allowance()
    print(f"Override: type {OVERRIDE_COMMAND} as your whole message"
          + ('; the phrase "continue anyway" also works (switched on)' if phrase_on() else
             "; the phrase \"continue anyway\" is off"))
    print("Credit allowance after an override: "
          + ("no cap" if allowance is None else f"{amount(allowance)} per chat"))
    print(f"Login source: {'on' if login_source_on() else 'off'}")
    pct, resets, label, source = current_figure(cache)
    rec = record(cache)
    if login_source_on() and rec.get("error") == "OtherPlan":
        print("Login source: not used here. The stored Claude Code login is for a different plan "
              "than this session (the desktop app and the command-line tool can be logged in "
              "to different plans).")
    elif login_source_on() and rec.get("error"):
        print(f"Login source problem: {rec['error']}")
    print("\n".join(plan_report(cache)[1]))
    if pct is None:
        print("Current reading: none. NOT GUARDED: nothing is warned about or blocked in this "
              "session until a source reports a reading")
        return 1
    print(f"Current reading: {limit_name(label)} at {pct:.0f}%, from the {source}")
    if until(resets):
        print(f"Resets in: {until(resets)}")
    windows = rec.get(WINDOW_KEYS.get(source, ""))
    if isinstance(windows, list):
        live = [w for w in windows if isinstance(w, list) and len(w) == 3 and not reset_passed(w[2])]
        if live:
            print("Every window, and when it resets (local time):")
            print("\n".join(describe(live)))
    if describe_spend(rec.get("spend")):
        print(describe_spend(rec.get("spend")))
    return 0


def cmd_statusline(args):
    """Record what Claude Code passed to the status line and print a short usage line. With
    `--then "<command>"` the same input is then handed to that command (a status line the user
    already had), whose output is the status line."""
    raw = sys.stdin.read()
    then = args[args.index("--then") + 1] if "--then" in args[:-1] else None
    try:
        data = json.loads(raw)
    except Exception:
        data = None
    if not isinstance(data, dict):
        return subprocess.run(then, shell=True, input=raw, text=True).returncode if then else 0
    cache = load_cache()
    windows = plan_windows(data.get("rate_limits") if isinstance(data.get("rate_limits"), dict) else None)
    cost = number((data.get("cost") or {}).get("total_cost_usd") if isinstance(data.get("cost"), dict)
                  else None, 0, MAX_ALLOWANCE)
    try:                                    # a status line must print even if nothing can be saved
        if cost is not None and data.get("session_id"):
            part(cache, "costs")[str(data["session_id"])] = [cost, time.time()]
            save_cache(cache)
        if windows:
            store_reading(cache, "sl", windows)
    except OSError:
        pass
    if then:
        sys.stdout.flush()
        return subprocess.run(then, shell=True, input=raw, text=True).returncode
    if "--quiet" not in args:
        short = {"5-hour": "5h", "Weekly (all models)": "wk"}
        print(" | ".join(f"{short.get(label, label)} {pct:.0f}%" for label, pct, _ in windows)
              or "usage: no plan data")
    return 0


def cmd_check(args=()):
    if os.environ.get("CC_RESERVE_USAGE_CREDITS_LOGIN_SOURCE", "").lower() == "off":
        print("The login source is switched off by CC_RESERVE_USAGE_CREDITS_LOGIN_SOURCE=off; nothing was read.")
        return 2
    cache = load_cache()
    try:
        windows = fetch_windows(cache)
    except OtherPlan:
        print("The stored Claude Code login is for a different plan than this session.")
        return 2
    except NoLogin as e:
        print(f"Login source failed: {e}. Run /login in Claude Code, then try again.")
        return 1
    except Exception as e:
        # Only the error's type and HTTP status: its text could carry the login.
        print(f"Login source failed: {type(e).__name__} {getattr(e, 'code', '')}".strip())
        print("If the login is missing or expired, run /login in Claude Code and try again.")
        return 1
    save_cache(cache)
    if "--fields" in args:
        print("Fields the usage address returned with a value (names only): " + ", ".join(_FIELDS))
    print("Login source works. Plan usage now:")
    print("\n".join(describe(windows)))
    if describe_spend(record(cache).get("spend")):
        print(describe_spend(record(cache).get("spend")))
    return 0


def cmd_login_source(args):
    if not args or args[0] not in ("on", "off"):
        print("usage: cc_reserve_usage_credits.py login-source on|off")
        return 2
    config = load_json(CONFIG)
    config["login_source"] = args[0] == "on"
    save_json(CONFIG, config)
    if args[0] == "off":  # forget the reading it produced
        cache = load_cache()
        for rec in cache.get("orgs", {}).values():
            for key in ("pct", "resets_at", "label", "error", "fetched", "windows"):
                rec.pop(key, None)
        save_cache(cache)
    print(f"Login source is now {args[0]}.")
    return 0


def cmd_set(args):
    """Save a threshold or the credit allowance in config.json."""
    usage = "usage: cc_reserve_usage_credits.py set warn N | set stop N | set allowance N|off | set phrase on|off"
    if len(args) != 2 or args[0] not in ("warn", "stop", "allowance", "phrase"):
        print(usage)
        return 2
    name, raw = args
    config = load_json(CONFIG)
    if name == "phrase":
        if raw.lower() not in ("on", "off"):
            print(usage)
            return 2
        value = True if raw.lower() == "on" else None
    elif name == "allowance":
        value = None if raw.lower() == "off" else number(raw, 0, MAX_ALLOWANCE)
        value = value + 0.0 if value is not None else None          # -0 is 0
        if value is None and raw.lower() != "off":
            print("The allowance must be a number of 0 or more, or \"off\".")
            return 2
    else:
        value = number(raw, 1, 100)
        warn = value if name == "warn" else number(config.get("warn"), 1, 100) or 90.0
        stop = value if name == "stop" else number(config.get("stop"), 1, 100) or 97.0
        if value is None or warn >= stop:
            print(f"Not saved: both must be between 1 and 100, with wind-down below stop "
                  f"(wind-down {warn if value is not None else raw}, stop {stop if value is not None else raw}).")
            return 2
    if value is None:
        config.pop(name, None)
    else:
        config[name] = value
    save_json(CONFIG, config)
    if name == "phrase":
        print(("On: typing \"continue anyway\" as a whole message now lifts the guard for that chat, "
               "at any usage level, until the window resets. It is ordinary English: typed in answer "
               "to an unrelated question it still counts, and that chat can then spend usage credits. "
               "Claude Code shows a line each time an override is accepted.") if value else
              f"Off: only the typed command {OVERRIDE_COMMAND} lifts the guard.")
    elif name == "allowance":
        print("Credit allowance: " + ("no cap." if value is None else f"{amount(value)} per chat after an override."))
    else:
        print(f"Saved: {'wind down' if name == 'warn' else 'block new work'} at {value:g}%.")
    if os.environ.get("CC_RESERVE_USAGE_CREDITS_" + name.upper()):
        print(f"Note: CC_RESERVE_USAGE_CREDITS_{name.upper()} is set in the environment and wins over the saved value.")
    return 0


def cmd_statusline_command(args=()):
    import shutil
    os.makedirs(STATE, mode=0o700, exist_ok=True)
    private(STATE, 0o700)
    stable = os.path.join(STATE, "cc_reserve_usage_credits.py")
    if os.path.abspath(__file__) != os.path.abspath(stable):
        shutil.copyfile(os.path.abspath(__file__), stable)
    # -I: Python must not load modules from the script's own folder or from PYTHON* variables.
    then = ""
    if len(args) == 2 and args[0] == "--then":      # keep a status line the user already has
        then = " --then " + (subprocess.list2cmdline([args[1]]) if os.name == "nt" else shlex.quote(args[1]))
    print(f'python3 -I "{stable}" statusline{then}')
    return 0


def cli_main(argv):
    """Run one command. A state folder that cannot be written (a sandboxed shell, a read-only
    disk) gets one plain line and exit 3, not a traceback."""
    if argv[0] == "statusline":
        return cmd_statusline(argv[1:])
    if not state_readable():
        print(f"cc-reserve-usage-credits cannot read its state folder ({STATE}) from this shell, so it "
              "cannot tell what is set or what the current reading is. Nothing was read or changed. "
              "If this shell is sandboxed, run the same command in your own terminal.")
        return 3
    try:
        return run_command(argv)
    except OSError as e:
        print(f"cc-reserve-usage-credits could not write its state folder ({STATE}): "
              f"{e.strerror or type(e).__name__}. Nothing was saved. If this shell is sandboxed, "
              "run the same command in your own terminal.")
        return 3


def state_readable():
    """False when the state folder or the cache in it exists but may not be read (a sandboxed
    shell). Without this an unreadable cache would look like 'no reading yet'."""
    try:
        for path in (STATE, CACHE):
            try:
                os.stat(path)
            except (FileNotFoundError, NotADirectoryError):
                return True                    # nothing there yet (or not a folder): writing will say
        os.listdir(STATE)
        with open(CACHE):
            pass
    except OSError:
        return False
    return True


def run_command(argv):
    cmd, args = argv[0], argv[1:]
    if cmd == "status":
        return cmd_status()
    if cmd == "statusline":
        return cmd_statusline(args)
    if cmd == "check":
        return cmd_check(args)
    if cmd == "login-source":
        return cmd_login_source(args)
    if cmd == "plans":
        return cmd_plans()
    if cmd == "set":
        return cmd_set(args)
    if cmd == "statusline-command":
        return cmd_statusline_command(args)
    print(__doc__)
    return 2


if __name__ == "__main__":
    if len(sys.argv) > 1:
        try:
            sys.stdout.reconfigure(errors="replace")
        except Exception:
            pass
        sys.exit(cli_main(sys.argv[1:]))
    try:
        hook_main()
    except SystemExit:
        raise
    except Exception:
        pass
