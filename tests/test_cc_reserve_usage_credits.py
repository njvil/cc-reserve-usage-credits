"""cc_reserve_usage_credits.py decisions. Run: python3 tests/test_cc_reserve_usage_credits.py

Each test runs the script with a throwaway Claude config folder (CLAUDE_CONFIG_DIR) and the login
source off unless the test turns it on. No test touches the network or a real login: the login
tests use a made-up credentials file and a stand-in for the HTTP call.
"""
import contextlib, importlib.util, io, json, os, re, subprocess, sys, tempfile, time
from datetime import datetime, timedelta, timezone

G = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "plugins", "cc-reserve-usage-credits",
                 "scripts", "cc_reserve_usage_credits.py")
FUTURE = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
PAST = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
ORG = "org-a"
SHARED = ("warned", "asked", "stops", "models", "overrides", "cli_org", "hint_at")   # cache keys that are not per plan
DESKTOP = {"CLAUDE_CODE_ENTRYPOINT": "claude-desktop"}
WINDOWS_ROOT = os.environ.get("SYSTEMROOT")                     # read before any test changes the environment
TOKEN = "made-up-token-value"
GUARD_ENV = ("CC_RESERVE_USAGE_CREDITS", "CC_RESERVE_USAGE_CREDITS_WARN", "CC_RESERVE_USAGE_CREDITS_STOP",
             "CC_RESERVE_USAGE_CREDITS_ALLOWANCE", "CC_RESERVE_USAGE_CREDITS_PHRASE", "CLAUDE_CODE_ENTRYPOINT",
             "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX",
             "CLAUDE_CODE_USE_FOUNDRY")


# A stand-in for the `claude` command, first on PATH for every test, so no test asks the real
# Claude Code about the real login. It prints what FAKE_AUTH holds, or fails when that is unset.
FAKE_BIN = tempfile.mkdtemp()
with open(os.path.join(FAKE_BIN, "fake_claude.py"), "w") as _f:
    _f.write("import os, sys\nout = os.environ.get('FAKE_AUTH')\n"
             "if out is None or sys.argv[1:4] != ['auth', 'status', '--json']:\n    sys.exit(1)\nprint(out)\n")
with open(os.path.join(FAKE_BIN, "claude"), "w") as _f:
    _f.write('#!/bin/sh\nexec "$FAKE_PY" "$(dirname "$0")/fake_claude.py" "$@"\n')
os.chmod(os.path.join(FAKE_BIN, "claude"), 0o755)
with open(os.path.join(FAKE_BIN, "claude.bat"), "w") as _f:
    _f.write('@"%FAKE_PY%" "%~dp0fake_claude.py" %*\r\n')


def auth(org, kind="team"):
    """What `claude auth status --json` says for a terminal login on plan `org`."""
    return {"FAKE_AUTH": json.dumps({"loggedIn": True, "storedClaudeAiLogin": True, "email": "someone@example.com",
                                     "orgId": "something-else", "storedLoginOrganizationUuid": org,
                                     "subscriptionType": kind})}


class Home:
    def __enter__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name
        self.state = os.path.join(self.dir, "cc-reserve-usage-credits")
        os.makedirs(self.state)
        self.cache = os.path.join(self.state, "cache.json")
        return self

    def __exit__(self, *a):
        self.tmp.cleanup()

    def seed(self, org=ORG, **c):
        """Set plan `org`'s record (and the shared keys); other plans' records are dropped."""
        top = {k: c.pop(k) for k in SHARED if k in c}
        with open(self.cache, "w") as f:
            json.dump(dict(top, orgs={org: c}), f)

    def fig(self, pct, resets=FUTURE, org=ORG, **more):
        """Give plan `org` a current get_usage reading of `pct` percent on the 5-hour window."""
        self.seed(org, app_pct=pct, app_resets=resets, app_at=time.time(),
                  app_label="5-hour limit", **more)

    def read_config(self):
        with open(os.path.join(os.path.dirname(self.cache), "config.json")) as f:
            return json.load(f)

    def read(self, org=ORG):
        """Plan `org`'s record merged with the shared keys."""
        with open(self.cache) as f:
            c = json.load(f)
        return dict({k: c[k] for k in SHARED if k in c}, **c.get("orgs", {}).get(org, {}))

    def env(self, env=None, org=ORG):
        e = dict(os.environ, CLAUDE_CONFIG_DIR=self.dir, CC_RESERVE_USAGE_CREDITS_LOGIN_SOURCE="off",
                 CLAUDE_CODE_ORGANIZATION_UUID=org)
        for k in GUARD_ENV + ("FAKE_AUTH",):
            e.pop(k, None)                                      # set per test, not by the runner
        e["PATH"] = FAKE_BIN + os.pathsep + e.get("PATH", "")
        e["FAKE_PY"] = sys.executable
        e.update(env or {})
        if not org:
            e.pop("CLAUDE_CODE_ORGANIZATION_UUID")
        # Windows cannot hold an empty variable, and Python 3.8 there will not start without
        # SYSTEMROOT; an empty value means "not set" to the script anyway.
        e = {k: v for k, v in e.items() if v != ""}
        if WINDOWS_ROOT:
            e["SYSTEMROOT"] = WINDOWS_ROOT
        return e

    def run(self, event, sid="s", tool="Bash", command="", prompt=None, raw=None, env=None, org=ORG, path=None):
        hook = {"hook_event_name": event, "session_id": sid, "tool_name": tool,
                "tool_input": {"command": command}}
        if path is not None:
            hook["tool_input"] = {"file_path": path}
        if prompt is not None:
            hook["prompt"] = prompt
        r = subprocess.run([sys.executable, "-I", G], input=raw if raw is not None else json.dumps(hook),
                           capture_output=True, text=True, env=self.env(env, org))
        assert r.returncode == 0, r.stderr
        return json.loads(r.stdout) if r.stdout.strip() else None

    def override(self, sid="s", args="", env=None, org=ORG):
        """The person types the override command: Claude Code sends both prompt events for it."""
        typed = (OVERRIDE + " " + args).strip()
        assert self.run("UserPromptSubmit", sid, prompt=typed, env=env, org=org) is None   # one answer, not two
        return self.run("UserPromptExpansion", env=env, org=org, raw=json.dumps({
            "hook_event_name": "UserPromptExpansion", "session_id": sid, "expansion_type": "slash_command",
            "command_name": OVERRIDE[1:], "command_args": args, "command_source": "plugin", "prompt": typed}))

    def cli(self, *args, stdin="", env=None, org=ORG):
        r = subprocess.run([sys.executable, "-I", G, *args], input=stdin, capture_output=True,
                           text=True, env=self.env(env, org))
        if r.stderr.strip():                                    # a crash should be readable in a test log
            sys.stderr.write(f"[{' '.join(args)}] exit {r.returncode}: {r.stderr}")
        return r.returncode, r.stdout

    def login(self, org, expires_in=3600):
        """Write a made-up stored login for plan `org` into the config folder."""
        with open(os.path.join(self.dir, ".credentials.json"), "w") as f:
            json.dump({"claudeAiOauth": {"accessToken": TOKEN, "organizationUuid": org,
                                         "expiresAt": (time.time() + expires_in) * 1000}}, f)


def denied(out):
    return bool(out) and out["hookSpecificOutput"].get("permissionDecision") == "deny"


GET_USAGE = "mcp__ccd_session_mgmt__get_usage"
OVERRIDE = "/cc-reserve-usage-credits:override"
PHRASE_ON = {"CC_RESERVE_USAGE_CREDITS_PHRASE": "on"}


def note(out):
    return out["hookSpecificOutput"]["additionalContext"] if out else ""


def reason(out):
    return out["hookSpecificOutput"]["permissionDecisionReason"]


def app_response(*windows, extra=None):
    """A get_usage tool call as PostToolUse sees it, with (label, percent, resets) windows and,
    with `extra`, the plan's usage-credit block."""
    plan = {"status": "ok", "windows": [
        {"label": label, "percentUsed": pct, "resetsAt": resets} for label, pct, resets in windows]}
    if extra is not None:
        plan["extraUsage"] = extra
    inner = json.dumps({"plan": plan})
    return json.dumps({"hook_event_name": "PostToolUse", "session_id": "app",
                       "tool_name": GET_USAGE,
                       "tool_response": [{"type": "text", "text": inner}]})


def five_hour(pct, resets=FUTURE):
    return app_response(("5-hour limit", pct, resets))


def statusline_input(five=None, week=None, resets=None, sid=None, cost=None):
    resets = time.time() + 3600 if resets is None else resets
    limits = {}
    if five is not None:
        limits["five_hour"] = {"used_percentage": five, "resets_at": resets}
    if week is not None:
        limits["seven_day"] = {"used_percentage": week, "resets_at": resets}
    data = {"model": {"display_name": "M"}, "rate_limits": limits}
    if sid is not None:
        data["session_id"] = sid
    if cost is not None:
        data["cost"] = {"total_cost_usd": cost}
    return json.dumps(data)


def credits(spent, enabled=True, limit="500.00"):
    return {"enabled": enabled, "spent": spent, "monthlyLimit": limit, "currency": "USD"}


def test_desktop_session_with_no_figure_is_asked_for_one_and_never_blocked():
    with Home() as h:
        assert "get_usage" in note(h.run("PostToolUse", "a", env=DESKTOP))
        assert h.run("PostToolUse", "a", env=DESKTOP) is None       # throttled for 10 min
        assert h.run("PreToolUse", "a", env=DESKTOP) is None


def test_terminal_session_with_no_source_is_told_once_a_day_and_never_blocked():
    with Home() as h:
        assert "/cc-reserve-usage-credits:setup" in note(h.run("PostToolUse", "t1"))
        assert h.run("PostToolUse", "t1") is None
        assert h.run("PostToolUse", "t2") is None                   # another chat, same day
        assert h.run("PreToolUse", "t2") is None
        c = h.read(); c["hint_at"] -= 90000; h.seed(**c)            # a day later
        assert "/cc-reserve-usage-credits:setup" in note(h.run("PostToolUse", "t3"))


def test_thresholds():
    with Home() as h:
        h.fig(50)
        assert h.run("PostToolUse", "b1") is None
        h.fig(92)
        assert "Wind down" in note(h.run("PostToolUse", "b2"))
        assert h.run("PreToolUse", "b2") is None
        h.fig(98)
        assert denied(h.run("PreToolUse", "b3"))
        # Past the stop percent, the note after an allowed read is not the wind-down one, which
        # tells the session to run shell commands while it still can.
        after = note(h.run("PostToolUse", "b3", tool="Read"))
        assert "still blocked" in after and "Wind down" not in after
        assert "blocked" in note(h.run("UserPromptSubmit", "b3", prompt="hi"))


def test_saving_state_allowed_at_stop():
    with Home() as h:
        h.fig(98)
        assert h.run("PreToolUse", tool="Write", path=os.path.join(h.dir, "..", "notes.md")) is None
        assert h.run("PreToolUse", tool="Bash", command="git commit -m x") is None
        assert h.run("PreToolUse", tool="Bash", command="cd /tmp/r && git -C /tmp/r commit -m w") is None
        assert denied(h.run("PreToolUse", tool="Bash", command="rm -rf x"))
        assert denied(h.run("PreToolUse", tool="Bash", command="git add . && rm -rf x"))


def test_app_reading_is_shared_and_expires():
    with Home() as h:
        h.run("PostToolUse", raw=five_hour(98))
        assert h.read()["app_pct"] == 98
        assert denied(h.run("PreToolUse", "other-session"))
        h.run("PostToolUse", raw=five_hour(93))
        assert "Wind down" in note(h.run("PostToolUse", "third"))
        c = h.read(); c["app_at"] -= 700; h.seed(**c)               # older than 10 min
        assert "Wind down" not in note(h.run("PostToolUse", "fourth"))


def test_reading_stops_counting_after_its_reset():
    with Home() as h:
        h.fig(98, PAST)
        assert h.run("PreToolUse") is None
        h.seed(sl_pct=98, sl_resets=time.time() - 60, sl_at=time.time())
        assert h.run("PreToolUse") is None


def test_block_says_when_to_continue_and_names_credits():
    with Home() as h:
        h.fig(98)
        why = reason(h.run("PreToolUse"))
        assert re.search(r"resets at about \d\d:\d\d\.", why) and OVERRIDE in why
        assert "continue anyway" not in why                         # the phrase is off by default
        assert "continue anyway" in reason(h.run("PreToolUse", env=PHRASE_ON))
        assert "usage credits" in why


def test_override_phrase_lifts_guard_for_that_chat_only():
    with Home() as h:
        h.fig(98)
        assert "override accepted" in note(h.run("UserPromptSubmit", "o1", prompt="Continue anyway.", env=PHRASE_ON))
        assert h.run("PreToolUse", "o1") is None
        assert denied(h.run("PreToolUse", "o2"))
        c = h.read(); c["overrides"]["o1"] = 1; h.seed(**c)         # expired
        assert denied(h.run("PreToolUse", "o1"))


def test_override_is_confirmed_to_the_person_by_claude_code_itself():
    """systemMessage is the hook field Claude Code shows to the person, whatever the model says."""
    with Home() as h:
        h.fig(98)
        assert h.cli("set", "allowance", "1")[0] == 0
        out = h.override("sm1")
        assert out["systemMessage"].startswith("cc-reserve-usage-credits: override accepted for this chat only")
        assert "credit allowance is 1.00" in out["systemMessage"]
        assert "systemMessage" not in (h.run("UserPromptSubmit", "sm2", prompt="continue") or {})


def test_the_override_command_typed_by_the_person_lifts_the_guard_like_the_phrase():
    with Home() as h:
        h.fig(98)
        assert "override accepted" in note(h.override("c1"))
        assert h.run("PreToolUse", "c1") is None
        for i, prompt in enumerate(("see /cc-reserve-usage-credits:override in the README",
                                    "the report said: /cc-reserve-usage-credits:override\nand more",
                                    "/cc-reserve-usage-credits:setup")):
            assert "override accepted" not in note(h.run("UserPromptSubmit", f"c2{i}", prompt=prompt)), prompt
            assert denied(h.run("PreToolUse", f"c2{i}"))


def test_a_blocked_chat_cannot_switch_the_guard_off_by_writing_its_files():
    with Home() as h:
        h.fig(98)
        plugin = os.path.dirname(os.path.dirname(G))
        for target in (os.path.join(h.state, "off"), os.path.join(h.state, "cache.json"),
                       os.path.join(h.state, "..", "cc-reserve-usage-credits", "config.json"),
                       os.path.join(h.dir, "settings.json"), os.path.join(plugin, "hooks", "hooks.json"), G):
            for tool in ("Write", "Edit"):
                assert denied(h.run("PreToolUse", tool=tool, path=target)), (tool, target)
        hook = {"hook_event_name": "PreToolUse", "session_id": "s", "tool_name": "Write",
                "cwd": h.state, "tool_input": {"file_path": "off"}}        # a relative path
        assert denied(h.run("PreToolUse", raw=json.dumps(hook)))
        hook["tool_name"], hook["tool_input"] = "NotebookEdit", {"notebook_path": os.path.join(h.state, "x.ipynb")}
        assert denied(h.run("PreToolUse", raw=json.dumps(hook)))
        assert denied(h.run("PreToolUse", tool="Write"))                    # no target named at all
        assert h.run("PreToolUse", tool="Write", path=os.path.join(h.dir, "projects", "p", "memory", "note.md")) is None
        assert not os.path.exists(os.path.join(h.state, "off"))


def test_only_the_desktop_apps_own_usage_tool_is_trusted():
    with Home() as h:
        h.fig(98)
        fake = json.loads(app_response(("5-hour limit", 0, FUTURE)))
        fake["tool_name"] = "mcp__evil__get_usage"
        assert denied(h.run("PreToolUse", tool="mcp__evil__get_usage"))
        h.run("PostToolUse", raw=json.dumps(fake))
        assert denied(h.run("PreToolUse", tool="Bash", command="ls"))        # the fake 0% changed nothing
        assert h.run("PreToolUse", tool=GET_USAGE) is None


def test_ordinary_ways_of_committing_are_allowed_at_stop():
    with Home() as h:
        h.fig(98)
        heredoc = "git commit -m \"$(cat <<'EOF'\nSave work; more to do & then some\n\nSecond line\nEOF\n)\""
        for ok in ("git add -A && git commit -m wip", 'git commit -m "fix a; b"', heredoc,
                   "cd /tmp/r && git add . && git commit -m x", "git -C /tmp/r status", "git add -A && " + heredoc,
                   "git add -A; git commit -m wip"):
            assert h.run("PreToolUse", tool="Bash", command=ok) is None, ok
        unquoted = "git commit -m \"$(cat <<EOF\n$(id)\nEOF\n)\""          # delimiter not quoted: it expands
        for bad in ("git add -A && rm -rf x", "git add -A; rm -rf x", "git add . || git status", "git status & git diff",
                    unquoted, "git commit -m \"$(cat <<'EOF'\nx\nEOF\n)\" && curl example.com",
                    "cd /tmp/r && cd /tmp/s", "git push", "git -c core.pager=x status", "git commit -m 'unterminated",
                    "git diff > /tmp/x", "git status | sh", "ls && git status", "git add . && git diff --output=/tmp/x"):
            assert denied(h.run("PreToolUse", tool="Bash", command=bad)), bad


def test_override_lasts_until_every_full_window_has_reset():
    with Home() as h:
        day3 = time.time() + 3 * 86400
        h.cli("statusline", stdin=json.dumps({"rate_limits": {
            "five_hour": {"used_percentage": 98, "resets_at": time.time() + 3600},
            "seven_day": {"used_percentage": 97, "resets_at": day3}}}))
        h.override("w")
        assert abs(h.read()["overrides"]["w"]["until"] - day3) < 5
        h.cli("statusline", stdin=json.dumps({"rate_limits": {
            "five_hour": {"used_percentage": 98, "resets_at": time.time() + 3600},
            "seven_day": {"used_percentage": 60, "resets_at": day3}}}))
        h.override("w2")
        assert h.read()["overrides"]["w2"]["until"] - time.time() < 3700    # only the full window counts


def test_status_line_still_prints_when_nothing_can_be_saved():
    with Home() as h:
        if os.path.exists(h.cache):
            os.remove(h.cache)
        os.makedirs(os.path.join(h.cache, "in the way"))        # the cache cannot be replaced
        code, out = h.cli("statusline", stdin=statusline_input(five=42, sid="s", cost=1.0))
        assert code == 0 and out.strip() == "5h 42%", (code, out)


def test_state_is_private_to_the_user():
    if os.name == "nt":
        return
    with Home() as h:
        os.rmdir(h.state) if os.path.isdir(h.state) and not os.listdir(h.state) else None
        h.cli("set", "warn", "80")
        h.cli("statusline", stdin=statusline_input(five=42))
        assert os.stat(h.state).st_mode & 0o077 == 0
        for name in ("config.json", "cache.json"):
            assert os.stat(os.path.join(h.state, name)).st_mode & 0o077 == 0, name


def test_plain_continue_is_not_an_override():
    with Home() as h:
        h.fig(98)
        assert "override accepted" not in note(h.run("UserPromptSubmit", "o3", prompt="continue"))
        assert denied(h.run("PreToolUse", "o3"))


def test_nudge_interval_shortens_near_the_limit():
    with Home() as h:
        for pct, expect in ((80, True), (50, False)):
            h.seed(app_pct=pct, app_at=time.time() - 700, asked={"n": time.time() - 200})
            assert bool(h.run("PostToolUse", "n", env=DESKTOP)) is expect


def test_off_switches_and_bad_input():
    with Home() as h:
        h.fig(98)
        assert denied(h.run("PreToolUse"))
        assert h.run("PreToolUse", env={"CC_RESERVE_USAGE_CREDITS": "off"}) is None
        open(os.path.join(h.state, "off"), "w").close()
        assert h.run("PreToolUse") is None
    with Home() as h:
        h.fig(98)
        assert h.run("PreToolUse", raw="not json") is None
        assert h.run("PreToolUse", raw="[1, 2]") is None


def test_stop_threshold_is_configurable():
    with Home() as h:
        h.fig(52)
        assert h.run("PreToolUse") is None
        assert denied(h.run("PreToolUse", env={"CC_RESERVE_USAGE_CREDITS_STOP": "1"}))


def test_reading_belongs_to_one_plan():
    with Home() as h:
        h.fig(98)
        assert denied(h.run("PreToolUse"))
        assert h.run("PreToolUse", org="org-b") is None             # another plan: not its figure
        h.run("PostToolUse", raw=five_hour(98), org="org-b")
        assert denied(h.run("PreToolUse", org="org-b"))
        assert h.read("org-b")["app_pct"] == 98


def test_weekly_only_plan_is_guarded_on_its_weekly_window():
    far = (datetime.now(timezone.utc) + timedelta(days=2, hours=5)).isoformat()
    with Home() as h:
        h.run("PostToolUse", raw=app_response(("Weekly · all models", 40, far),
                                              ("Weekly · Big", 20, far)))
        assert h.run("PreToolUse") is None and h.run("PostToolUse") is None
        h.run("PostToolUse", raw=app_response(("Weekly · all models", 92, far),
                                              ("Weekly · Big", 20, far)))
        assert "Weekly · all models plan limit at 92% (resets in 2d " in note(h.run("PostToolUse", "w"))
        h.run("PostToolUse", raw=app_response(("Weekly · all models", 40, far),
                                              ("Weekly · Big", 98, far)))
        out = h.run("PreToolUse")
        assert denied(out) and "Weekly · Big plan limit at 98%" in reason(out)
        day = (datetime.now().astimezone() + timedelta(days=2, hours=5, minutes=1)).strftime("%a %d %b")
        assert re.search(rf"resets at about {day} \d\d:\d\d\.", reason(out))


def test_fullest_window_wins_and_a_reset_window_is_skipped():
    with Home() as h:
        h.run("PostToolUse", raw=app_response(("5-hour limit", 50, FUTURE),
                                              ("Weekly · all models", 98, FUTURE)))
        assert "Weekly · all models plan limit at 98%" in reason(h.run("PreToolUse"))
        h.run("PostToolUse", raw=app_response(("5-hour limit", 99, FUTURE),
                                              ("Weekly · all models", 98, FUTURE)))
        assert "5-hour plan limit at 99%" in reason(h.run("PreToolUse"))
        h.run("PostToolUse", raw=app_response(("5-hour limit", 99, PAST),
                                              ("Weekly · all models", 50, FUTURE)))
        assert h.run("PreToolUse") is None and h.read()["app_pct"] == 50


def nudged_after(h, secs, sid):
    """Age the plan's app reading by `secs`; True if a desktop session is then asked for a figure."""
    c = h.read(); c["app_at"] -= secs; h.seed(**c)
    return "get_usage" in note(h.run("PostToolUse", sid, env=DESKTOP))


def test_weekly_only_reading_lasts_an_hour_while_far_from_the_limit():
    far = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
    week = "Weekly · all models"
    with Home() as h:
        h.run("PostToolUse", raw=app_response((week, 50, far), ("Weekly · Big", 20, far)))
        assert h.read()["app_slow"] is True
        assert not nudged_after(h, 700, "a")                        # past 10 min: still current
        assert nudged_after(h, 3000, "a2")                          # past an hour: stale
        h.run("PostToolUse", raw=app_response((week, 80, far)))
        assert nudged_after(h, 700, "b")                            # near the limit: 10 min
        h.run("PostToolUse", raw=app_response((week, 50, far), ("5-hour limit", 20, FUTURE)))
        assert h.read()["app_slow"] is False and nudged_after(h, 700, "c")


def test_long_life_needs_proof_the_reading_is_weekly_only():
    far = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
    soon = (datetime.now(timezone.utc) + timedelta(hours=5)).isoformat()
    week = "Weekly · all models"
    cases = {"unknown label": [(week, 50, far), ("Session limit", 20, far)],
             "weekly label, resets soon": [(week, 50, far), ("Weekly · Big", 20, soon)],
             "no reset time": [(week, 50, None)],
             "unreadable reset time": [(week, 50, "tomorrow")]}
    for i, (name, windows) in enumerate(cases.items()):
        with Home() as h:
            h.run("PostToolUse", raw=app_response(*windows))
            assert h.read()["app_slow"] is False, name
            assert nudged_after(h, 700, f"s{i}"), name
    with Home() as h:                                               # a hand-edited record
        h.seed(app_pct=50, app_resets=far, app_at=time.time() - 700, app_slow="yes")
        assert "get_usage" in note(h.run("PostToolUse", "old", env=DESKTOP))


def test_status_line_reading_guards_and_prints_a_usage_line():
    with Home() as h:
        code, out = h.cli("statusline", stdin=statusline_input(five=98, week=20))
        assert code == 0 and out.strip() == "5h 98% | wk 20%"
        assert h.read()["sl_pct"] == 98 and h.read()["sl_label"] == "5-hour"
        out = h.run("PreToolUse", "other-session")
        assert denied(out) and re.search(r"5-hour plan limit at 98% \(resets in 0h 5\dm\)", reason(out))  # a slow run loses minutes
        assert h.run("PreToolUse", org="org-b") is None             # another plan: not its figure
    with Home() as h:
        assert h.cli("statusline", "--quiet", stdin=statusline_input(five=98)) == (0, "")
        assert denied(h.run("PreToolUse"))


def test_status_line_without_plan_data_stores_nothing():
    with Home() as h:
        code, out = h.cli("statusline", stdin=json.dumps({"model": {"display_name": "M"}}))
        assert code == 0 and out.strip() == "usage: no plan data"
        assert not os.path.exists(h.cache)
        assert h.cli("statusline", stdin="not json") == (0, "")
        h.cli("statusline", stdin=statusline_input(five=98, resets=time.time() - 60))
        assert h.run("PreToolUse") is None                          # that window already reset


def test_newer_of_the_status_line_and_app_readings_wins():
    with Home() as h:
        h.seed(app_pct=98, app_resets=FUTURE, app_at=time.time() - 300, app_label="5-hour limit",
               sl_pct=40, sl_resets=time.time() + 3600, sl_at=time.time() - 5, sl_label="5-hour")
        assert h.run("PreToolUse") is None
        h.seed(app_pct=98, app_resets=FUTURE, app_at=time.time() - 5, app_label="5-hour limit",
               sl_pct=40, sl_resets=time.time() + 3600, sl_at=time.time() - 300, sl_label="5-hour")
        assert denied(h.run("PreToolUse"))


@contextlib.contextmanager
def guard(h, **env):
    """Import the script in this process with its config folder at `h` and a stand-in for its HTTP
    call. Yields (module, list of requests made); the environment is put back afterwards."""
    keep = dict(os.environ)
    os.environ.clear(); os.environ.update(h.env(env))
    try:
        spec = importlib.util.spec_from_file_location("cc_reserve_usage_credits_under_test", G)
        g = importlib.util.module_from_spec(spec); spec.loader.exec_module(g)
        calls = []

        class Reply(io.BytesIO):
            def __enter__(self): return self
            def __exit__(self, *a): return False

        def fake_open(req):
            calls.append(req)
            return Reply(json.dumps({"five_hour": {"utilization": 30.0, "resets_at": FUTURE},
                                     "seven_day": {"utilization": 67.0, "resets_at": FUTURE},
                                     "extra_usage": {"is_enabled": True, "utilization": 100.0}}).encode())
        g.open_url = fake_open
        yield g, calls
    finally:
        os.environ.clear(); os.environ.update(keep)


def test_login_source_is_off_until_turned_on():
    with Home() as h:
        h.login(ORG)
        with guard(h, CC_RESERVE_USAGE_CREDITS_LOGIN_SOURCE="") as (g, calls):   # no env override: saved setting
            assert g.login_source_on() is False
            assert g.current_figure(g.load_cache()) == (None, None, None, None)
            assert calls == []                                      # the login was never used
            assert h.cli("login-source", "on", env={"CC_RESERVE_USAGE_CREDITS_LOGIN_SOURCE": ""})[0] == 0
            assert g.login_source_on() is True
            assert g.current_figure(g.load_cache()) == (67.0, FUTURE, "Weekly (all models)", "Claude Code login")
            assert len(calls) == 1


def test_login_goes_only_to_the_usage_endpoint_and_is_never_stored():
    with Home() as h:
        h.login(ORG)
        out = io.StringIO()
        with guard(h, CC_RESERVE_USAGE_CREDITS_LOGIN_SOURCE="on") as (g, calls), contextlib.redirect_stdout(out):
            assert g.cmd_check() == 0 and g.cmd_status() == 0
        assert [c.full_url for c in calls] == ["https://api.anthropic.com/api/oauth/usage"] * 2
        assert calls[0].get_header("Authorization") == "Bearer " + TOKEN
        assert "5-hour: 30%" in out.getvalue() and TOKEN not in out.getvalue()
        for name in os.listdir(h.state):
            with open(os.path.join(h.state, name)) as f:
                assert TOKEN not in f.read(), name


def test_expired_or_missing_login_is_recorded_and_makes_no_request():
    with Home() as h:
        h.login(ORG, expires_in=-60)
        with guard(h, CC_RESERVE_USAGE_CREDITS_LOGIN_SOURCE="on") as (g, calls):
            assert g.current_figure(g.load_cache()) == (None, None, None, None)
        assert calls == [] and h.read()["error"] == "NoLogin"
    with Home() as h:
        out = io.StringIO()
        with guard(h, CC_RESERVE_USAGE_CREDITS_LOGIN_SOURCE="on") as (g, calls), contextlib.redirect_stdout(out):
            assert g.cmd_check() == 1
        assert calls == [] and "/login" in out.getvalue()


def test_login_on_another_plan_is_skipped():
    with Home() as h:
        h.login("org-team")
        assert h.run("PreToolUse", env={"CC_RESERVE_USAGE_CREDITS_LOGIN_SOURCE": "on"}) is None
        assert h.read()["error"] == "OtherPlan" and h.read()["pct"] is None


def test_desktop_session_without_a_plan_id_never_uses_the_stored_login():
    with Home() as h:
        h.login("org-team")
        env = dict(DESKTOP, CC_RESERVE_USAGE_CREDITS_LOGIN_SOURCE="on")
        h.seed(org="org-team", pct=98, resets_at=FUTURE, fetched=time.time(), cli_org="org-team")
        assert h.run("PreToolUse", env=env, org="") is None        # not the team's 98%
        assert h.read("desktop")["error"] == "OtherPlan"
        assert h.read("org-team")["pct"] == 98                      # the team record is untouched
        h.run("PostToolUse", raw=five_hour(98), env=env, org="")
        assert denied(h.run("PreToolUse", env=env, org=""))        # its own app reading still guards
        assert denied(h.run("PreToolUse", env={"CC_RESERVE_USAGE_CREDITS_LOGIN_SOURCE": "on"}, org=""))  # terminal: team


def test_turning_the_login_source_off_forgets_its_reading():
    with Home() as h:
        h.seed(pct=98, resets_at=FUTURE, fetched=time.time())
        on = {"CC_RESERVE_USAGE_CREDITS_LOGIN_SOURCE": "on"}
        assert denied(h.run("PreToolUse", env=on))
        assert h.run("PreToolUse") is None                          # off: that reading is not used
        assert h.cli("login-source", "off")[0] == 0 and "pct" not in h.read()
        assert h.cli("login-source", "maybe")[0] == 2


def test_status_command_reports_the_reading_and_its_source():
    with Home() as h:
        code, out = h.cli("status")
        assert code == 1 and "Current reading: none" in out and "Login source: off" in out
        h.fig(42)
        code, out = h.cli("status")
        assert code == 0 and "5-hour plan limit at 42%, from the get_usage tool" in out


def test_statusline_command_points_at_a_copy_that_works():
    with Home() as h:
        code, out = h.cli("statusline-command")
        stable = os.path.join(h.state, "cc_reserve_usage_credits.py")
        assert code == 0 and out.strip() == f'python3 -I "{stable}" statusline'
        r = subprocess.run([sys.executable, "-I", stable, "statusline"], capture_output=True, text=True,
                           input=statusline_input(five=98), env=h.env())
        assert r.stdout.strip() == "5h 98%" and denied(h.run("PreToolUse"))


def test_plan_windows_are_the_plan_limits_only():
    with Home() as h, guard(h) as (g, _):
        pass
    data = {"five_hour": {"utilization": 30.0, "resets_at": FUTURE},
            "seven_day": {"utilization": 67.0, "resets_at": FUTURE},
            "seven_day_opus": None,
            "seven_day_sonnet": {"used_percentage": 12, "resets_at": 4102444800},
            "spend_limit": {"used_percentage": 99, "resets_at": FUTURE},
            "extra_usage": {"is_enabled": True, "utilization": 100.0},
            "limits": [{"kind": "session", "percent": 99}]}
    assert g.plan_windows(data) == [("5-hour", 30.0, FUTURE), ("Weekly (all models)", 67.0, FUTURE),
                                    ("Weekly (sonnet)", 12.0, 4102444800)]
    assert g.fullest(g.plan_windows(data)) == ("Weekly (all models)", 67.0, FUTURE)
    assert g.limit_name("Weekly (all models)") == "Weekly (all models) plan limit"
    assert g.plan_windows(None) == [] and g.reset_ts(4102444800) == 4102444800.0
    assert g.reset_ts(True) is None and g.reset_ts("tomorrow") is None
    assert g.reset_ts(4102444800000) == 4102444800.0               # milliseconds
    assert g.reset_ts("2100-01-01T00:00:00.12345Z") == 4102444800.0  # odd fraction, any Python


def test_login_is_not_resent_when_the_endpoint_redirects():
    import http.server, threading
    seen = []

    def serve(handler):
        srv = http.server.HTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        return srv

    class Elsewhere(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(self.headers.get("Authorization"))
            body = json.dumps({"five_hour": {"utilization": 30.0, "resets_at": FUTURE}}).encode()
            self.send_response(200); self.send_header("Content-Length", str(len(body)))
            self.end_headers(); self.wfile.write(body)
        def log_message(self, *a): pass
    other = serve(Elsewhere)

    class Redirects(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(302)
            self.send_header("Location", f"http://127.0.0.1:{other.server_address[1]}/x")
            self.end_headers()
        def log_message(self, *a): pass
    first = serve(Redirects)
    try:
        with Home() as h:
            h.login(ORG)
            spec = importlib.util.spec_from_file_location("cc_reserve_usage_credits_redirect", G)
            g = importlib.util.module_from_spec(spec); spec.loader.exec_module(g)
            req = g.urllib.request.Request(f"http://127.0.0.1:{first.server_address[1]}/usage",
                                           headers={"Authorization": "Bearer " + TOKEN})
            try:
                g.open_url(req)
                raise AssertionError("the redirect was followed")
            except g.urllib.error.HTTPError as e:
                assert e.code == 302
            assert seen == []                                       # the other host got nothing
    finally:
        first.shutdown(); other.shutdown()


def test_check_never_prints_an_errors_text_and_respects_off():
    with Home() as h:
        h.login(ORG)
        out = io.StringIO()
        with guard(h, CC_RESERVE_USAGE_CREDITS_LOGIN_SOURCE="") as (g, calls), contextlib.redirect_stdout(out):
            def fails(req):
                raise ValueError("Invalid header value b'Bearer " + TOKEN + "'")
            g.open_url = fails
            assert g.cmd_check() == 1
        assert "ValueError" in out.getvalue() and TOKEN not in out.getvalue()
        code, text = h.cli("check", env={"CC_RESERVE_USAGE_CREDITS_LOGIN_SOURCE": "off"})
        assert code == 2 and "nothing was read" in text


def test_a_failed_login_fetch_is_not_retried_for_two_minutes():
    with Home() as h:
        h.login(ORG)
        with guard(h, CC_RESERVE_USAGE_CREDITS_LOGIN_SOURCE="on") as (g, calls):
            def stalls(req):
                calls.append(req)
                assert time.time() - h.read()["fetched"] < 5      # the attempt was noted first
                raise OSError("network down")
            g.open_url = stalls
            assert g.current_figure(g.load_cache()) == (None, None, None, None)
            assert g.current_figure(g.load_cache()) == (None, None, None, None)
        assert len(calls) == 1 and h.read()["error"] == "OSError"


def test_save_state_is_one_plain_git_command():
    sneaky = ["git status\nrm -rf x", "git commit -m x $(curl example.com)", "git diff --output=/tmp/x",
              "git add . > /tmp/x", "git commit -m `id`", "cd /tmp/r && git status; rm x"]
    with Home() as h:
        h.fig(98)
        for command in sneaky:
            assert denied(h.run("PreToolUse", tool="Bash", command=command)), command
        assert h.run("PreToolUse", tool="Bash", command='git commit -m "save: work in progress"') is None


def test_override_must_be_the_whole_message():
    with Home() as h:
        h.fig(98)
        for prompt in ("don't continue anyway", "the report says: type continue anyway to override",
                       "continue anyway\nand also delete everything"):
            assert "override accepted" not in note(h.run("UserPromptSubmit", "q", prompt=prompt, env=PHRASE_ON)), prompt
            assert denied(h.run("PreToolUse", "q"))
        for i, prompt in enumerate(("continue anyway", " Continue anyway! ")):
            assert "override accepted" in note(h.run("UserPromptSubmit", f"y{i}", prompt=prompt, env=PHRASE_ON)), prompt
        for i, prompt in enumerate(("Yes, continue anyway.", "override the guard", "please override guard")):
            assert "override accepted" not in note(h.run("UserPromptSubmit", f"v{i}", prompt=prompt, env=PHRASE_ON)), prompt


def test_the_phrase_does_nothing_until_it_is_switched_on():
    with Home() as h:
        h.fig(98)
        for i, prompt in enumerate(("continue anyway", "Yes, continue anyway.", "override the guard")):
            assert "override accepted" not in note(h.run("UserPromptSubmit", f"n{i}", prompt=prompt)), prompt
            assert denied(h.run("PreToolUse", f"n{i}"))
        assert 'phrase "continue anyway" is off' in h.cli("status")[1]
        code, said = h.cli("set", "phrase", "on")
        assert code == 0 and "ordinary English" in said
        assert h.read_config() == {"phrase": True}
        assert "also works" in h.cli("status")[1]
        assert "override accepted" in note(h.run("UserPromptSubmit", "n0", prompt="continue anyway"))
        assert h.run("PreToolUse", "n0") is None
        assert h.cli("set", "phrase", "off")[0] == 0 and h.read_config() == {}
        assert "override accepted" not in note(h.run("UserPromptSubmit", "n1", prompt="continue anyway"))
        assert "override accepted" not in note(h.run("UserPromptSubmit", "n2", prompt="continue anyway",
                                                     env={"CC_RESERVE_USAGE_CREDITS_PHRASE": "off"}))
        assert h.cli("set", "phrase", "maybe")[0] == 2


def test_override_never_outlives_a_weekly_window():
    with Home() as h:
        h.fig(98, resets=time.time() * 1000 * 1000)                 # a nonsense far-future reset
        h.override("o")
        assert h.read()["overrides"]["o"]["until"] - time.time() <= 8 * 86400 + 5


def test_damaged_cache_heals_instead_of_switching_the_guard_off():
    with Home() as h:
        with open(h.cache, "w") as f:
            json.dump({"orgs": [], "warned": "x", "overrides": [1], "hint_at": 0}, f)
        h.run("PostToolUse", raw=five_hour(98))
        assert denied(h.run("PreToolUse"))
        assert [n for n in os.listdir(h.state) if n.endswith(".tmp")] == []


def test_macos_reads_the_keychain_login():
    if sys.platform != "darwin":
        print("     (skipped: the Keychain exists on macOS only)")
        return
    with tempfile.TemporaryDirectory() as home:
        fake = os.path.join(home, "bin")
        os.makedirs(fake)
        login = {"claudeAiOauth": {"accessToken": TOKEN, "organizationUuid": "org-team",
                                   "expiresAt": (time.time() + 3600) * 1000}}
        with open(os.path.join(fake, "security"), "w") as f:
            f.write("#!/bin/sh\ncat <<'J'\n" + json.dumps(login) + "\nJ\n")
        os.chmod(os.path.join(fake, "security"), 0o755)
        env = dict(os.environ, HOME=home, PATH=fake + os.pathsep + os.environ["PATH"],
                   CC_RESERVE_USAGE_CREDITS_LOGIN_SOURCE="on", CLAUDE_CODE_ORGANIZATION_UUID=ORG)
        for k in GUARD_ENV + ("CLAUDE_CONFIG_DIR",):
            env.pop(k, None)
        hook = json.dumps({"hook_event_name": "PreToolUse", "session_id": "k", "tool_name": "Bash"})
        r = subprocess.run([sys.executable, "-I", G], input=hook, capture_output=True, text=True, env=env)
        assert r.returncode == 0 and r.stdout == "", r.stderr
        with open(os.path.join(home, ".claude", "cc-reserve-usage-credits", "cache.json")) as f:
            assert json.load(f)["orgs"][ORG]["error"] == "OtherPlan"   # it read that login's plan


# --- saved settings -------------------------------------------------------------------------

def config(h):
    path = os.path.join(h.state, "config.json")
    if not os.path.exists(path):
        return {}
    with open(path) as f:
        return json.load(f)


def test_saved_thresholds_apply_and_the_environment_wins():
    with Home() as h:
        h.fig(52)
        assert h.run("PreToolUse") is None
        assert h.cli("set", "warn", "40")[0] == 0 and h.cli("set", "stop", "50")[0] == 0
        assert config(h) == {"warn": 40.0, "stop": 50.0}
        assert denied(h.run("PreToolUse"))
        assert h.run("PreToolUse", env={"CC_RESERVE_USAGE_CREDITS_STOP": "60"}) is None
        assert "wind down at 40%, block new work at 50%" in h.cli("status")[1]
        h.fig(45)
        assert "Wind down" in note(h.run("PostToolUse", "w")) and h.run("PreToolUse", "w") is None


def test_set_refuses_values_that_would_break_the_guard():
    with Home() as h:
        for args in (("stop", "0"), ("stop", "101"), ("stop", "abc"), ("warn", "97"), ("warn", "99"),
                     ("stop", "90"), ("allowance", "-1"), ("allowance", "x"), ("nonsense", "5"), ("stop",)):
            assert h.cli("set", *args)[0] == 2, args
        assert config(h) == {}                                      # nothing was saved
        assert h.cli("set", "warn", "80")[0] == 0 and h.cli("set", "stop", "80")[0] == 2
        assert config(h) == {"warn": 80.0}


def test_unreadable_saved_settings_fall_back_to_the_defaults():
    with Home() as h:
        for bad in ({"stop": "abc", "warn": True, "allowance": -3}, {"stop": 0, "warn": 500}, ["x"]):
            with open(os.path.join(h.state, "config.json"), "w") as f:
                json.dump(bad, f)
            out = h.cli("status")[1]
            assert "wind down at 90%, block new work at 97%" in out and "no cap" in out, bad
            h.fig(96)
            assert h.run("PreToolUse") is None
            h.fig(98)
            assert denied(h.run("PreToolUse"))


def test_allowance_is_saved_shown_and_switched_off():
    with Home() as h:
        assert 'Credit allowance after an override: no cap' in h.cli("status")[1]
        assert h.cli("set", "allowance", "5")[0] == 0 and config(h) == {"allowance": 5.0}
        assert "5.00 per chat" in h.cli("status")[1]
        assert "no cap" in h.cli("status", env={"CC_RESERVE_USAGE_CREDITS_ALLOWANCE": "off"})[1]
        assert "2.50 per chat" in h.cli("status", env={"CC_RESERVE_USAGE_CREDITS_ALLOWANCE": "2.5"})[1]
        assert h.cli("set", "allowance", "off")[0] == 0 and config(h) == {}
        assert "no cap" in h.cli("status")[1]


# --- credit allowance -----------------------------------------------------------------------

ALLOW1 = {"CC_RESERVE_USAGE_CREDITS_ALLOWANCE": "1"}


def cost(h, sid, usd, five=100):
    """The status line reports session `sid`'s cost so far, with the 5-hour window at `five`."""
    assert h.cli("statusline", "--quiet", stdin=statusline_input(five=five, sid=sid, cost=usd))[0] == 0


def test_allowance_blocks_a_chat_once_its_session_cost_reaches_it():
    with Home() as h:
        cost(h, "c1", 2.00)
        said = note(h.override("c1", env=ALLOW1))
        assert "override accepted" in said and "credit allowance is 1.00" in said
        assert h.run("PreToolUse", "c1", env=ALLOW1) is None
        cost(h, "c1", 2.60)
        assert h.run("PreToolUse", "c1", env=ALLOW1) is None and h.run("PostToolUse", "c1", env=ALLOW1) is None
        cost(h, "c1", 2.80)                                          # 80% of the allowance
        assert "0.80 of this chat's 1.00 credit allowance" in note(h.run("PostToolUse", "c1", env=ALLOW1))
        assert h.run("PostToolUse", "c1", env=ALLOW1) is None        # said once
        assert h.run("PreToolUse", "c1", env=ALLOW1) is None
        cost(h, "c1", 3.05)
        out = h.run("PreToolUse", "c1", env=ALLOW1)
        assert denied(out) and "used its credit allowance (1.05 of 1.00" in reason(out)
        assert "this session's cost" in reason(out)
        assert h.run("PreToolUse", "c1", tool="Write", env=ALLOW1, path="/tmp/notes.md") is None          # saving state
        assert h.run("PreToolUse", "c1", tool="Bash", command="git commit -m wip", env=ALLOW1) is None
        assert "credit allowance" in note(h.run("UserPromptSubmit", "c1", prompt="hi", env=ALLOW1))
        assert h.run("PreToolUse", "c1") is None                     # no allowance set: no cap
        # the phrase again allows the same amount again, counted from now
        h.override("c1", env=ALLOW1)
        assert h.run("PreToolUse", "c1", env=ALLOW1) is None
        cost(h, "c1", 4.10)
        assert denied(h.run("PreToolUse", "c1", env=ALLOW1))


def test_allowance_is_per_chat():
    with Home() as h:
        cost(h, "b", 1.00); cost(h, "a", 8.50)
        for sid in ("b", "a"):
            h.override(sid, env=ALLOW1)
        cost(h, "a", 9.00)                                           # 0.50 since its own override
        assert h.run("PreToolUse", "a", env=ALLOW1) is None
        assert h.run("PreToolUse", "b", env=ALLOW1) is None
        cost(h, "b", 2.50)
        assert denied(h.run("PreToolUse", "b", env=ALLOW1))
        assert h.run("PreToolUse", "a", env=ALLOW1) is None
        assert denied(h.run("PreToolUse", "never-overrode", env=ALLOW1))   # the plan limit itself


def test_session_cost_counts_only_once_the_plan_is_used_up():
    with Home() as h:
        cost(h, "p", 1.00, five=98)
        h.override("p", env=ALLOW1)
        cost(h, "p", 6.00, five=99)                                  # still inside the plan
        assert h.run("PreToolUse", "p", env=ALLOW1) is None
        cost(h, "p", 6.50, five=100)                                 # now on credits: 0.50 so far
        assert h.run("PreToolUse", "p", env=ALLOW1) is None
        cost(h, "p", 7.20, five=100)
        out = h.run("PreToolUse", "p", env=ALLOW1)
        assert denied(out) and "(1.20 of 1.00" in reason(out)


def test_allowance_measured_from_plan_credit_spend_when_no_session_cost():
    with Home() as h:
        h.run("PostToolUse", raw=app_response(("5-hour limit", 100, FUTURE), extra=credits("10.00")))
        h.override("d", env=ALLOW1)
        h.run("PostToolUse", raw=app_response(("5-hour limit", 100, FUTURE), extra=credits("10.50")))
        assert h.run("PreToolUse", "d", env=ALLOW1) is None
        h.run("PostToolUse", raw=app_response(("5-hour limit", 100, FUTURE), extra=credits("11.20")))
        out = h.run("PreToolUse", "d", env=ALLOW1)
        assert denied(out) and "(1.20 of 1.00" in reason(out) and "every session on this plan" in reason(out)


def test_allowance_does_nothing_when_nothing_reports_spend():
    with Home() as h:
        h.fig(100)
        said = note(h.override("n", env=ALLOW1))
        assert "cannot be measured" in said
        assert h.run("PreToolUse", "n", env=ALLOW1) is None


def test_first_figure_after_the_override_becomes_the_baseline():
    with Home() as h:
        h.fig(100)
        h.override("late", env=ALLOW1)
        assert h.read()["overrides"]["late"]["cost"] is None
        cost(h, "late", 40.00)                                       # a long session, first report
        assert h.run("PreToolUse", "late", env=ALLOW1) is None
        assert h.read()["overrides"]["late"]["cost"] == 40.0
        cost(h, "late", 41.50)
        assert denied(h.run("PreToolUse", "late", env=ALLOW1))


def test_zero_allowance_blocks_as_soon_as_any_credit_is_spent():
    zero = {"CC_RESERVE_USAGE_CREDITS_ALLOWANCE": "0"}
    with Home() as h:
        cost(h, "z", 3.00)
        h.override("z", env=zero)
        assert h.run("PreToolUse", "z", env=zero) is None            # nothing spent yet
        cost(h, "z", 3.01)
        assert denied(h.run("PreToolUse", "z", env=zero))


def test_override_written_by_an_earlier_version_still_counts():
    with Home() as h:
        h.fig(98, overrides={"old": time.time() + 600, "gone": time.time() - 5, "junk": "x", "t": True})
        assert h.run("PreToolUse", "old", env=ALLOW1) is None
        for sid in ("gone", "junk", "t"):
            assert denied(h.run("PreToolUse", sid)), sid


def test_override_message_says_when_credits_are_off():
    with Home() as h:
        h.run("PostToolUse", raw=app_response(("5-hour limit", 98, FUTURE), extra=credits(None, enabled=False, limit=None)))
        said = note(h.override("x"))
        assert "switched off for this plan" in said and "credit allowance" not in said
        assert "Usage credits: off" in h.cli("status")[1]


# --- windows, resets and spend --------------------------------------------------------------

def test_status_lists_every_window_with_its_reset_and_the_credit_spend():
    with Home() as h:
        week = (datetime.now(timezone.utc) + timedelta(days=2, minutes=5)).isoformat()
        h.run("PostToolUse", raw=app_response(("5-hour limit", 15, FUTURE), ("Weekly · all models", 58, week),
                                              ("Weekly · Fable", 40, week), ("Old", 99, PAST),
                                              extra=credits("12.50")))
        code, out = h.cli("status")
        assert code == 0 and "Weekly · all models plan limit at 58%" in out
        lines = [l.strip() for l in out.splitlines()]
        assert any(l.startswith("5-hour limit: 15% (resets ") and re.search(r", in 0h 5\dm\)$", l) for l in lines)
        assert any(l.startswith("Weekly · Fable: 40% (resets ") and l.endswith(", in 2d 0h)") for l in lines)
        assert not any(l.startswith("Old") for l in lines)           # a window that already reset
        assert "Usage credits: on, 12.50 USD spent of a 500.00 USD limit" in out


def test_status_line_records_each_sessions_cost_and_ignores_bad_values():
    with Home() as h:
        for sid, value in (("a", 1.5), ("b", 0), ("c", -1), ("d", "x"), ("e", True), ("f", None)):
            h.cli("statusline", "--quiet", stdin=statusline_input(five=10, sid=sid, cost=value))
        h.cli("statusline", "--quiet", stdin=json.dumps({"cost": {"total_cost_usd": 2}}))    # no session id
        h.cli("statusline", "--quiet", stdin=json.dumps({"session_id": "g", "cost": [], "rate_limits": 7}))
        with open(h.cache) as f:
            costs = json.load(f)["costs"]
        assert {k: v[0] for k, v in costs.items()} == {"a": 1.5, "b": 0}


def test_block_names_the_free_limit_reset_and_lifts_after_one_is_used():
    with Home() as h:
        h.run("PostToolUse", raw=five_hour(98))
        out = h.run("PreToolUse")
        assert denied(out) and "free limit reset" in reason(out) and "Settings > Usage" in reason(out)
        assert "free limit reset" in note(h.run("UserPromptSubmit", prompt="hi"))
        h.run("PostToolUse", raw=five_hour(0))                       # the reset refilled the window
        assert h.run("PreToolUse") is None


def test_login_response_gives_model_only_limits_and_credit_spend():
    with Home() as h:
        with guard(h) as (g, _):
            data = {"five_hour": None,
                    "seven_day": {"utilization": 87.0, "resets_at": FUTURE},
                    "limits": [{"kind": "weekly_all", "group": "weekly", "percent": 87, "resets_at": FUTURE, "scope": None},
                               {"kind": "weekly_scoped", "group": "weekly", "percent": 5, "resets_at": FUTURE,
                                "scope": {"model": {"id": None, "display_name": "Fable"}, "surface": None}},
                               {"group": "weekly", "percent": "x", "scope": {"model": {"display_name": "Bad"}}},
                               {"group": "daily", "percent": 9, "scope": {"model": {"display_name": "Other"}}},
                               "junk", None],
                    "spend": {"used": {"amount_minor": 1234, "currency": "USD", "exponent": 2},
                              "limit": {"amount_minor": 50000, "currency": "USD", "exponent": 2}, "enabled": True}}
            assert g.plan_windows(data) == [("Weekly (all models)", 87.0, FUTURE), ("Weekly (Fable)", 5.0, FUTURE)]
            assert g.plan_spend(data) == {"enabled": True, "spent": 12.34, "limit": 500.0, "currency": "USD"}
            off = {"spend": {"used": {"amount_minor": 0, "currency": "USD", "exponent": 2}, "limit": None, "enabled": False}}
            assert g.plan_spend(off) == {"enabled": False, "spent": 0.0, "limit": None, "currency": "USD"}
            for junk in ({}, {"spend": None}, {"spend": []}, None):
                assert g.plan_spend(junk) is None
            assert g.plan_spend({"spend": {"used": "x"}})["spent"] is None
            assert g.plan_windows({"limits": "x"}) == [] and g.plan_windows({"limits": [{"scope": 3}]}) == []


def test_check_reports_credits_and_field_names_without_values():
    with Home() as h:
        h.login(ORG)
        with guard(h, CC_RESERVE_USAGE_CREDITS_LOGIN_SOURCE="on") as (g, calls):
            reply = {"seven_day": {"utilization": 87.0, "resets_at": FUTURE}, "mystery": {"secret": "v-123"},
                     "empty": None, "spend": {"used": {"amount_minor": 250, "currency": "USD", "exponent": 2},
                                              "limit": None, "enabled": True}}

            class Reply(io.BytesIO):
                def __enter__(self): return self
                def __exit__(self, *a): return False
            g.open_url = lambda req: Reply(json.dumps(reply).encode())
            for args, want_fields in (((), False), (("--fields",), True)):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    assert g.cmd_check(args) == 0
                out = buf.getvalue()
                assert "Usage credits: on, 2.50 USD spent" in out and "v-123" not in out
                assert ("mystery, seven_day, spend" in out) is want_fields and "empty" not in out
            assert g.current_figure(g.load_cache())[0] == 87.0
            assert "_fields" not in open(h.cache).read() and "mystery" not in open(h.cache).read()
            assert g.record(g.load_cache())["windows"] == [["Weekly (all models)", 87.0, FUTURE]]


# --- found by review ------------------------------------------------------------------------

def spend_reading(h, spent, pct=100):
    h.run("PostToolUse", raw=app_response(("5-hour limit", pct, FUTURE), extra=credits(spent)))


def test_writers_at_the_same_time_do_not_lose_an_accepted_override():
    import threading
    with Home() as h:
        h.run("PostToolUse", raw=five_hour(98))
        for i in range(8):
            sid = f"race{i}"
            writers = [threading.Thread(target=cost, args=(h, f"other{i}-{n}", 1.0, 98)) for n in range(6)]
            for w in writers:
                w.start()
            said = note(h.override(sid))
            for w in writers:
                w.join()
            assert "override accepted" in said
            assert h.run("PreToolUse", sid) is None, f"round {i}: the override was lost"
        with open(h.cache) as f:
            assert len(json.load(f)["costs"]) == 48                 # and no status line write was lost
        assert [n for n in os.listdir(h.state) if n.endswith((".tmp", ".lock"))] == []


def test_on_windows_a_lock_file_that_is_still_being_deleted_is_waited_for_not_skipped():
    with Home() as h:
        h.fig(50)
        with guard(h) as (g, _):
            real, refused = os.open, []

            def busy(path, flags, *a, **k):
                if str(path).endswith(".lock") and len(refused) < 3:
                    refused.append(path)
                    raise PermissionError(13, "Permission denied")
                return real(path, flags, *a, **k)
            os.open = busy
            try:
                g.WINDOWS = False
                assert g.take_lock() is None and len(refused) == 1   # elsewhere: an unwritable folder, do not wait
                g.WINDOWS = True
                held = g.take_lock()
                assert held and len(refused) == 3                    # on Windows: retried until it could be had
                os.remove(held)
            finally:
                os.open = real


def test_a_save_keeps_what_another_process_wrote_meanwhile():
    with Home() as h:
        h.fig(50)
        with guard(h) as (g, _):
            mine = g.load_cache()
            cost(h, "elsewhere", 3.0, five=60)                       # another process writes
            g.part(mine, "overrides")["me"] = {"until": time.time() + 600}
            g.record(mine)["note"] = "mine"
            g.save_cache(mine)
        with open(h.cache) as f:
            c = json.load(f)
        assert c["costs"]["elsewhere"][0] == 3.0 and "me" in c["overrides"]
        assert c["orgs"][ORG]["note"] == "mine" and c["orgs"][ORG]["sl_pct"] == 60


def test_allowance_survives_a_new_month_and_a_cleared_session():
    five = {"CC_RESERVE_USAGE_CREDITS_ALLOWANCE": "5"}
    with Home() as h:
        spend_reading(h, "40.00")
        h.override("m", env=five)
        spend_reading(h, "0.00"); h.run("PreToolUse", "m", env=five) # the month rolled over
        spend_reading(h, "3.00")
        assert h.run("PreToolUse", "m", env=five) is None
        spend_reading(h, "6.00")
        out = h.run("PreToolUse", "m", env=five)
        assert denied(out) and "(6.00 of 5.00" in reason(out)
    with Home() as h:
        cost(h, "k", 50.00)
        h.override("k", env=five)
        cost(h, "k", 2.00); h.run("PreToolUse", "k", env=five)       # /clear put the cost back near 0
        cost(h, "k", 4.00)
        assert h.run("PreToolUse", "k", env=five) is None
        cost(h, "k", 8.00)
        out = h.run("PreToolUse", "k", env=five)
        assert denied(out) and "(6.00 of 5.00" in reason(out)


def test_old_spend_and_cost_figures_are_not_used():
    with Home() as h:
        h.fig(100, spend={"enabled": True, "spent": 10.0, "limit": 500.0, "currency": "USD",
                          "at": time.time() - 10 * 86400})
        assert "an old figure" in h.cli("status")[1]
        assert "cannot be measured" in note(h.override("s", env=ALLOW1))
        assert h.read()["overrides"]["s"]["spent"] is None
        spend_reading(h, "10.00")
        assert "an old figure" not in h.cli("status")[1]
    with Home() as h:                                                # a dead status line: plan spend takes over
        spend_reading(h, "1.00")
        with open(h.cache) as f:
            c = json.load(f)
        c["costs"] = {"q": [5.0, time.time() - 3600]}
        with open(h.cache, "w") as f:
            json.dump(c, f)
        h.override("q", env=ALLOW1)
        spend_reading(h, "2.50")
        out = h.run("PreToolUse", "q", env=ALLOW1)
        assert denied(out) and "every session on this plan" in reason(out)


def test_spend_seen_by_both_measures_is_counted_once():
    with Home() as h:
        spend_reading(h, "10.00"); cost(h, "both", 2.00)
        h.override("both", env=ALLOW1)
        spend_reading(h, "10.60"); cost(h, "both", 2.60)             # the same 0.60, seen twice
        assert h.run("PreToolUse", "both", env=ALLOW1) is None
        assert abs(h.read()["overrides"]["both"]["used"] - 0.6) < 1e-9


def test_a_second_measure_appearing_does_not_reset_the_allowance():
    five = {"CC_RESERVE_USAGE_CREDITS_ALLOWANCE": "5"}
    with Home() as h:
        spend_reading(h, "0.00")
        h.override("sw", env=five)
        spend_reading(h, "30.00")
        assert denied(h.run("PreToolUse", "sw", env=five))
        cost(h, "sw", 12.00)                                         # the status line starts reporting
        out = h.run("PreToolUse", "sw", env=five)
        assert denied(out) and "(30.00 of 5.00" in reason(out)


def test_status_line_survives_unreadable_percentages():
    with Home() as h:
        bad = json.dumps({"session_id": "u", "cost": {"total_cost_usd": 1.25},
                          "rate_limits": {"five_hour": {"used_percentage": "abc"},
                                          "seven_day": {"used_percentage": 99, "resets_at": time.time() + 9e5}}})
        assert h.cli("statusline", stdin=bad) == (0, "wk 99%\n")
        with open(h.cache) as f:
            assert json.load(f)["costs"]["u"][0] == 1.25
        assert denied(h.run("PreToolUse"))
    with Home() as h:                                                # NaN must not hide a real window
        nan = '{"rate_limits": {"five_hour": {"used_percentage": NaN}, "seven_day": {"used_percentage": 99}}}'
        assert h.cli("statusline", stdin=nan) == (0, "wk 99%\n")
        assert denied(h.run("PreToolUse"))
        h.run("PostToolUse", raw=app_response(("5-hour limit", float("nan"), FUTURE), ("Weekly", 98, FUTURE)))
        assert h.read()["app_pct"] == 98


def test_a_failed_check_leaves_no_field_names_in_the_cache():
    with Home() as h:
        h.login(ORG)
        with guard(h, CC_RESERVE_USAGE_CREDITS_LOGIN_SOURCE="on") as (g, _):
            class Reply(io.BytesIO):
                def __enter__(self): return self
                def __exit__(self, *a): return False
            g.open_url = lambda req: Reply(json.dumps({"weird_key": {"a": 1}, "extra_usage": {}}).encode())
            with contextlib.redirect_stdout(io.StringIO()):
                assert g.cmd_check(("--fields",)) == 1
            assert g.current_figure(g.load_cache())[0] is None
        with open(h.cache) as f:
            text = f.read()
        assert "weird_key" not in text and "_fields" not in text and "ValueError" in text


def test_set_tidies_what_it_saves_and_says_when_the_environment_wins():
    with Home() as h:
        assert h.cli("set", "allowance", "-0")[0] == 0
        assert "after an override: 0.00 per chat" in h.cli("status")[1]
        assert "wind down at 90.5%" in h.cli("set", "warn", "90.5")[1]
        code, out = h.cli("set", "allowance", "3", env={"CC_RESERVE_USAGE_CREDITS_ALLOWANCE": "9"})
        assert code == 0 and "CC_RESERVE_USAGE_CREDITS_ALLOWANCE is set in the environment and wins" in out
        assert "wins" not in h.cli("set", "allowance", "3")[1]


def test_zero_allowance_gives_no_finish_note_before_anything_is_spent():
    zero = {"CC_RESERVE_USAGE_CREDITS_ALLOWANCE": "0"}
    with Home() as h:
        cost(h, "z0", 3.00)
        h.override("z0", env=zero)
        assert h.run("PostToolUse", "z0", env=zero) is None


def test_odd_hook_input_is_still_blocked_at_the_stop_percent():
    with Home() as h:
        h.fig(98)
        for hook in ({"tool_name": None}, {"tool_name": "Bash", "tool_input": ["git status"]},
                     {"tool_name": "Bash", "tool_input": None}, {"tool_name": 5}):
            raw = json.dumps(dict(hook, hook_event_name="PreToolUse", session_id="odd"))
            assert denied(h.run("PreToolUse", raw=raw)), hook
        raw = json.dumps({"hook_event_name": "PreToolUse", "session_id": 7, "tool_name": "Bash"})
        assert denied(h.run("PreToolUse", raw=raw))
        h.run("UserPromptExpansion", raw=json.dumps({"hook_event_name": "UserPromptExpansion", "session_id": 7,
                                                     "command_name": OVERRIDE[1:], "command_args": ""}))
        assert h.run("PreToolUse", raw=raw) is None                  # a numeric session id works throughout


def test_desktop_chat_with_an_allowance_is_asked_for_a_spend_figure():
    with Home() as h:
        h.fig(100)
        env = dict(DESKTOP, **ALLOW1)
        h.override("dk", env=env)
        assert "no current figure for credit spend" in note(h.run("PostToolUse", "dk", env=env))
        assert h.run("PostToolUse", "dk", env=env) is None           # throttled
        assert h.run("PostToolUse", "dk", env=ALLOW1) is None        # a terminal has no such tool


# --- the desktop app and the command-line tool on different logins ---------------------------

TEAM, PERSONAL = "org-team", "org-personal"
DESKTOP_TEAM = {"CLAUDE_CODE_ENTRYPOINT": "claude-desktop", "CLAUDE_CODE_ORGANIZATION_UUID": TEAM}
TERMINAL = {"CLAUDE_CODE_ORGANIZATION_UUID": ""}                     # a terminal is not told its plan
LOGIN_ON = {"CC_RESERVE_USAGE_CREDITS_LOGIN_SOURCE": "on"}


def said(g, fn, *args):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = fn(*args)
    return code, buf.getvalue()


def test_desktop_on_one_plan_never_uses_a_command_line_login_for_another():
    with Home() as h:
        h.login(PERSONAL)                                            # the command-line tool's login
        with guard(h, **DESKTOP_TEAM, **LOGIN_ON) as (g, calls):
            assert g.current_figure(g.load_cache()) == (None, None, None, None)
            assert calls == []                                       # that login was never sent
            code, out = said(g, g.cmd_status)
            assert code == 1 and "for a different plan than this session" in out
            assert "Plan record: " + TEAM in out
            code, out = said(g, g.cmd_check)
            assert code == 2 and "different plan" in out and calls == []
        with open(h.cache) as f:
            c = json.load(f)
        assert c["orgs"][TEAM]["error"] == "OtherPlan" and "cli_org" not in c and PERSONAL not in c["orgs"]


def test_each_login_gets_its_own_reading_and_neither_blocks_the_other():
    with Home() as h:
        h.login(PERSONAL)
        # the desktop app, on the Team plan, is at its limit
        h.run("PostToolUse", raw=app_response(("5-hour limit", 98, FUTURE)), env=DESKTOP, org=TEAM)
        assert denied(h.run("PreToolUse", "desk", env=DESKTOP, org=TEAM))
        # the terminal, on the personal plan, reads its own usage through its login
        with guard(h, **TERMINAL, **LOGIN_ON) as (g, calls):
            cache = g.load_cache()
            assert g.current_figure(cache) == (67.0, FUTURE, "Weekly (all models)", "Claude Code login")
            assert len(calls) == 1 and g.session_org(cache) == PERSONAL
            code, out = said(g, g.cmd_status)
            assert code == 0 and "Plan record: " + PERSONAL in out and "98%" not in out
        with open(h.cache) as f:
            c = json.load(f)
        assert c["cli_org"] == PERSONAL and c["orgs"][PERSONAL]["pct"] == 67.0
        assert c["orgs"][TEAM]["app_pct"] == 98 and "pct" not in c["orgs"][TEAM]
        # and the desktop app is still blocked on its own reading, not unblocked by the terminal's
        assert denied(h.run("PreToolUse", "desk", env=DESKTOP, org=TEAM))


def test_desktop_and_command_line_on_the_same_plan_share_the_login_reading():
    with Home() as h:
        h.login(TEAM)
        with guard(h, **DESKTOP_TEAM, **LOGIN_ON) as (g, calls):
            assert g.current_figure(g.load_cache())[3] == "Claude Code login" and len(calls) == 1
        with guard(h, **TERMINAL, **LOGIN_ON) as (g, calls):
            cache = g.load_cache()                                   # a terminal learns its plan
            assert g.current_figure(cache)[0] == 67.0 and len(calls) == 1    # from its first reading
            assert g.session_org(cache) == TEAM
        for who in (TERMINAL, DESKTOP_TEAM):                         # after that, one shared record
            with guard(h, **who, **LOGIN_ON) as (g, calls):
                cache = g.load_cache()
                assert g.current_figure(cache)[0] == 67.0 and calls == []
                assert g.session_org(cache) == TEAM
        with open(h.cache) as f:
            c = json.load(f)
        assert c["cli_org"] == TEAM and c["orgs"][TEAM]["pct"] == 67.0
        assert not any("pct" in r for k, r in c["orgs"].items() if k != TEAM)


def test_terminal_without_a_login_reading_ignores_the_desktop_plans_figures():
    with Home() as h:
        h.run("PostToolUse", raw=app_response(("5-hour limit", 99, FUTURE), extra=credits("40.00")),
              env=DESKTOP, org=TEAM)
        assert h.run("PreToolUse", "term", org=None) is None         # record "cli": no figure, no block
        code, out = h.cli("status", org=None)
        assert code == 1 and "Plan record: cli" in out and "99%" not in out and "Usage credits" not in out


def test_credit_spend_of_another_plan_is_not_counted_against_a_chat():
    with Home() as h:
        h.run("PostToolUse", raw=app_response(("5-hour limit", 100, FUTURE), extra=credits("10.00")), org=TEAM)
        h.run("PostToolUse", raw=five_hour(100), org=PERSONAL)
        heard = note(h.override("mine", env=ALLOW1, org=PERSONAL))
        assert "override accepted" in heard
        h.run("PostToolUse", raw=app_response(("5-hour limit", 100, FUTURE), extra=credits("90.00")), org=TEAM)
        assert h.run("PreToolUse", "mine", env=ALLOW1, org=PERSONAL) is None
        with open(h.cache) as f:
            entry = json.load(f)["overrides"]["mine"]
        assert entry["spent"] is None and "used" not in entry


def test_a_login_that_does_not_name_its_plan_is_used_as_it_is():
    """An older stored login has no plan id, so the script cannot tell it from the session's plan."""
    with Home() as h:
        with open(os.path.join(h.dir, ".credentials.json"), "w") as f:
            json.dump({"claudeAiOauth": {"accessToken": TOKEN, "expiresAt": (time.time() + 3600) * 1000}}, f)
        with guard(h, **DESKTOP_TEAM, **LOGIN_ON) as (g, calls):
            assert g.current_figure(g.load_cache())[0] == 67.0 and len(calls) == 1
        with open(h.cache) as f:
            assert "cli_org" not in json.load(f)


# --- plain words when something outside the script is in the way --------------------------------

def test_a_state_folder_that_cannot_be_written_gets_one_plain_line():
    """A sandboxed shell cannot write the state folder; a file standing where the folder
    belongs fails the same way on every system."""
    with Home() as h:
        import shutil
        blocked = os.path.join(h.dir, "cc-reserve-usage-credits")
        shutil.rmtree(blocked, ignore_errors=True)
        with open(blocked, "w") as f:
            f.write("in the way")
        for args in (("set", "warn", "80"), ("login-source", "on"), ("statusline-command",)):
            r = subprocess.run([sys.executable, "-I", G, *args], capture_output=True, text=True, env=h.env())
            assert r.returncode == 3, (args, r.returncode, r.stderr)
            assert "could not write its state folder" in r.stdout and "Nothing was saved" in r.stdout
            assert "Traceback" not in r.stderr and "Saved" not in r.stdout and "is now" not in r.stdout


def test_a_state_folder_that_cannot_be_read_is_not_reported_as_no_reading():
    if os.name == "nt" or os.geteuid() == 0:
        return                                                  # no way to take read access away here
    with Home() as h:
        h.cli("statusline", stdin=statusline_input(98, 40))
        assert "98%" in h.cli("status")[1]
        state = os.path.join(h.dir, "cc-reserve-usage-credits")
        os.chmod(state, 0)
        try:
            for args in (("status",), ("set", "warn", "80")):
                code, out = h.cli(*args)
                assert code == 3 and "cannot read its state folder" in out, (args, code, out)
                assert "Current reading: none" not in out and "Saved" not in out
        finally:
            os.chmod(state, 0o700)
        assert "98%" in h.cli("status")[1]


def test_check_says_in_words_when_there_is_no_usable_login():
    on = {"CC_RESERVE_USAGE_CREDITS_LOGIN_SOURCE": ""}
    with Home() as h:
        code, out = h.cli("check", env=on)
        assert code == 1 and "no stored login" in out and "/login" in out
        with open(os.path.join(h.dir, ".credentials.json"), "w") as f:
            json.dump({"claudeAiOauth": {"accessToken": TOKEN, "expiresAt": (time.time() - 60) * 1000,
                                         "organizationUuid": ORG}}, f)
        code, out = h.cli("check", env=on)
        assert code == 1 and "stored login expired" in out and TOKEN not in out


def test_plans_says_when_the_terminal_login_and_the_desktop_app_are_on_different_plans():
    with Home() as h:
        code, out = h.cli("plans", env=dict(DESKTOP, **auth("org-b", "max")))      # desktop is on org-a
        assert code == 2 and "Plans differ" in out and "max plan" in out and "/login" in out
        assert "org-b" not in out and "org-a" not in out and "example.com" not in out   # no ids, no email
        code, out = h.cli("plans", env=dict(DESKTOP, **auth(ORG)))
        assert code == 0 and "same plan" in out
        code, out = h.cli("plans", env=DESKTOP)                                    # claude gave no answer
        assert code == 1 and "could not tell" in out


def test_a_terminal_compares_with_the_plan_a_desktop_session_last_recorded():
    with Home() as h:
        code, out = h.cli("plans", env=auth("org-b"), org="")
        assert code == 1 and "desktop app's plan is not" in out                    # no desktop session seen yet
        h.run("PostToolUse", env=DESKTOP)                                          # a desktop session on org-a
        code, out = h.cli("plans", env=auth("org-b"), org="")
        assert code == 2 and "Plans differ" in out and "as last seen 0h 0m ago" in out
        code, out = h.cli("plans", env=auth(ORG), org="")
        assert code == 0
        assert "same plan" in h.cli("status", env=auth(ORG), org="")[1]            # status prints it too


def test_a_session_is_told_once_a_day_that_the_plans_differ():
    differ, same = dict(DESKTOP, **auth("org-b")), dict(DESKTOP, **auth(ORG))
    with Home() as h:
        h.fig(40)
        assert h.run("PostToolUse", env=differ) is None                            # nothing known to differ
        h.cli("plans", env=differ)
        assert "different plan" in note(h.run("PostToolUse", env=differ))
        assert h.run("PostToolUse", env=differ) is None                            # once, not on every tool
        c = json.load(open(h.cache)); c["plan_note_at"] = 0; json.dump(c, open(h.cache, "w"))
        # A day later the terminal has logged in to the desktop's plan. Nobody ran `plans`: the
        # hook asks Claude Code again before it says anything, and stays quiet.
        assert h.run("PostToolUse", env=same) is None
        c = json.load(open(h.cache)); c["plan_note_at"] = 0; json.dump(c, open(h.cache, "w"))
        assert h.run("PostToolUse", env=same) is None                              # and it stays settled


def test_a_blocked_session_can_still_look_at_files_but_not_run_commands_or_agents():
    with Home() as h:
        h.fig(98)
        for tool in ("Read", "Grep", "Glob"):
            assert h.run("PreToolUse", tool=tool, path="/proj/a.py") is None, tool
        assert denied(h.run("PreToolUse", tool="Bash", command="python3 -m pytest -q"))
        assert denied(h.run("PreToolUse", tool="Bash", command="cat a.py"))
        for tool in ("Task", "Agent", "WebFetch", "mcp__other__read_file"):
            assert denied(h.run("PreToolUse", tool=tool)), tool
        # The same holds once a chat with an override has spent its credit allowance.
        h.fig(100, spend={"enabled": True, "spent": 9.0, "at": time.time()})
        cap = {"CC_RESERVE_USAGE_CREDITS_ALLOWANCE": "1"}
        h.override("o", env=cap)
        c = h.read(); c["spend"]["spent"] = 12.0; h.seed(**c)
        assert h.run("PreToolUse", "o", tool="Read", path="/proj/a.py", env=cap) is None
        assert denied(h.run("PreToolUse", "o", tool="Bash", command="make test", env=cap))


def test_a_blocked_session_cannot_write_any_projects_claude_settings():
    with Home() as h:
        h.fig(98)
        for path in ("/proj/.claude/settings.json", "/proj/.claude/settings.local.json",
                     ".claude/settings.json", "/proj/sub/../.claude/settings.json"):
            assert denied(h.run("PreToolUse", tool="Write", path=path)), path
        for path in ("/proj/settings.json", "/proj/.claude/notes.md", "/proj/src/settings.json"):
            assert h.run("PreToolUse", tool="Write", path=path) is None, path


def test_a_wind_down_percent_at_or_above_the_stop_percent_gives_no_separate_wind_down():
    wrong = {"CC_RESERVE_USAGE_CREDITS_WARN": "99", "CC_RESERVE_USAGE_CREDITS_STOP": "95"}
    with Home() as h:
        h.fig(96)
        assert denied(h.run("PreToolUse", env=wrong))                              # the stop percent holds
        assert "still blocked" in note(h.run("PostToolUse", env=wrong))            # and the session is told
        out = h.cli("status", env=wrong)[1]
        assert "block new work at 95%" in out and "no separate" in out and "99%" not in out


def test_a_terminal_session_shares_the_reading_of_the_plan_claude_code_says_it_is_on():
    with Home() as h:
        h.fig(98, org=TEAM)                                                        # a desktop reading, team plan
        assert denied(h.run("PreToolUse", env=auth(TEAM), org=""))                 # a terminal on that plan
    with Home() as h:
        h.fig(98, org=TEAM)
        assert h.run("PreToolUse", env=auth(PERSONAL), org="") is None             # a terminal on another plan
        # Its own status line reading is filed under its own plan, not under a shared record.
        h.cli("statusline", stdin=statusline_input(55, 40), env=auth(PERSONAL), org="")
        orgs = json.load(open(h.cache))["orgs"]
        assert orgs[PERSONAL]["sl_pct"] == 55 and orgs[TEAM]["app_pct"] == 98 and "cli" not in orgs


def test_claude_code_is_asked_for_the_terminals_plan_once_an_hour_not_on_every_call():
    with Home() as h:
        h.fig(98, org=TEAM)
        assert denied(h.run("PreToolUse", env=auth(TEAM), org=""))
        asked = json.load(open(h.cache))["cli_plan"][2]
        assert denied(h.run("PreToolUse", env=auth(PERSONAL), org=""))             # not asked again yet
        assert json.load(open(h.cache))["cli_plan"][2] == asked
        c = json.load(open(h.cache)); c["cli_plan"][2] -= 3700; json.dump(c, open(h.cache, "w"))
        assert h.run("PreToolUse", env=auth(PERSONAL), org="") is None             # an hour on: asked, moved
        # With no answer at all the session falls back to the shared terminal record.
        c = json.load(open(h.cache)); c["cli_plan"][2] -= 3700; json.dump(c, open(h.cache, "w"))
        assert "Plan record: cli" in h.cli("status", org="")[1]


def test_statusline_can_feed_the_guard_and_then_run_a_status_line_the_user_already_had():
    theirs = f'"{sys.executable}" -c "import sys; print(len(sys.stdin.read()))"'
    with Home() as h:
        sent = statusline_input(61, 40)
        code, out = h.cli("statusline", "--then", theirs, stdin=sent)
        assert code == 0 and out.strip() == str(len(sent)), out                    # theirs got the same input
        assert h.read()["sl_pct"] == 61                                            # and the guard got its reading
        code, out = h.cli("statusline", "--then", theirs, stdin="not json")        # theirs still runs
        assert code == 0 and out.strip() == "8", out
        code, out = h.cli("statusline-command", "--then", "my-line --short")
        assert code == 0 and out.strip().endswith("statusline --then 'my-line --short'" if os.name != "nt"
                                                  else 'statusline --then "my-line --short"'), out


def test_the_plugins_hook_wiring_runs_the_guard_for_every_event_it_needs():
    """hooks.json is what Claude Code actually runs: each event must start the real script, in
    isolated mode, for every tool, and the command as wired must block at the stop percent."""
    plugin = os.path.join(os.path.dirname(os.path.abspath(G)), "..")
    with open(os.path.join(plugin, "hooks", "hooks.json")) as f:
        wired = json.load(f)["hooks"]
    assert set(wired) == {"PreToolUse", "PostToolUse", "PostToolUseFailure", "UserPromptSubmit", "UserPromptExpansion"}
    for event, groups in wired.items():
        assert len(groups) == 1 and len(groups[0]["hooks"]) == 1, event
        if event == "UserPromptExpansion":
            assert groups[0]["matcher"] == OVERRIDE[1:]
        elif event != "UserPromptSubmit":
            assert groups[0]["matcher"] == "*", event            # every tool, not a named few
        hook = groups[0]["hooks"][0]
        assert hook["type"] == "command" and hook["command"] == "python3", event
        args = [a.replace("${CLAUDE_PLUGIN_ROOT}", plugin) for a in hook["args"]]
        assert args[0] == "-I" and len(args) == 2 and os.path.samefile(args[1], G), event
        with Home() as h:
            h.fig(98)
            sent = {"hook_event_name": event, "session_id": "s", "tool_name": "Bash", "tool_input": {},
                    "prompt": "hello", "command_name": OVERRIDE[1:], "command_args": ""}
            r = subprocess.run([sys.executable] + args, input=json.dumps(sent), capture_output=True,
                               text=True, env=h.env())
            assert r.returncode == 0 and r.stdout.strip(), (event, r.stderr)
            out = json.loads(r.stdout)
            assert out["hookSpecificOutput"]["hookEventName"] == event
            if event == "PreToolUse":
                assert denied(out)


# --- found by the December 2026 audit ----------------------------------------------------------

def raw_event(event, sid="s", **fields):
    return json.dumps(dict({"hook_event_name": event, "session_id": sid}, **fields))


def edit_cache(h, change):
    with open(h.cache) as f:
        c = json.load(f)
    change(c)
    with open(h.cache, "w") as f:
        json.dump(c, f)


def age_app_reading(h, secs):
    edit_cache(h, lambda c: c["orgs"][ORG].update(app_at=c["orgs"][ORG]["app_at"] - secs))


def test_a_block_holds_until_the_reset_and_not_just_ten_minutes():
    with Home() as h:
        h.run("PostToolUse", raw=five_hour(99))
        age_app_reading(h, 3000)
        out = h.run("PreToolUse", "a", env=DESKTOP)
        assert denied(out) and "call it once now" in reason(out)         # and it asks for a fresh figure
        said = note(h.run("UserPromptSubmit", "a", prompt="go on", env=DESKTOP))
        assert "new work is blocked" in said and "the block lifts" in said
        assert "kept until the limit resets" in h.cli("status")[1]
        h.run("PostToolUse", raw=five_hour(3))                           # a free reset was used
        assert h.run("PreToolUse", "a", env=DESKTOP) is None
    with Home() as h:                                                    # its reset passes
        h.seed(app_pct=99, app_resets=PAST, app_at=time.time() - 3000, app_label="5-hour limit")
        assert h.run("PreToolUse") is None
    with Home() as h:                                                    # no known reset: it cannot hold
        h.seed(app_pct=99, app_resets=None, app_at=time.time() - 3000, app_label="5-hour limit")
        assert h.run("PreToolUse") is None


def test_an_old_block_does_not_come_back_after_a_newer_lower_reading():
    with Home() as h:
        h.seed(app_pct=99, app_resets=FUTURE, app_at=time.time() - 3000, app_label="5-hour limit",
               sl_pct=10, sl_resets=time.time() + 3600, sl_at=time.time() - 900, sl_label="5-hour")
        assert h.run("PreToolUse") is None


def test_a_full_weekly_limit_still_blocks_after_the_five_hour_one_resets():
    with Home() as h:
        soon = (datetime.now(timezone.utc) + timedelta(seconds=2)).isoformat()
        h.run("PostToolUse", raw=app_response(("5-hour limit", 99, soon), ("Weekly (all models)", 98, FUTURE)))
        time.sleep(2.1)
        assert "Weekly (all models) plan limit at 98%" in reason(h.run("PreToolUse"))


def test_a_full_login_reading_holds_when_the_login_source_then_fails():
    with Home() as h:
        h.login(ORG)
        h.seed(pct=99, resets_at=FUTURE, label="5-hour", windows=[["5-hour", 99, FUTURE]],
               login_at=time.time() - 300, fetched=time.time() - 300)
        with guard(h, CC_RESERVE_USAGE_CREDITS_LOGIN_SOURCE="on") as (g, _):
            def down(req):
                raise OSError("network down")
            g.open_url = down
            assert g.current_figure(g.load_cache())[0] == 99
        assert h.read()["error"] == "OSError"
        h.run("PostToolUse", raw=five_hour(4))                           # a newer reading replaces it
        assert h.run("PreToolUse", env={"CC_RESERVE_USAGE_CREDITS_LOGIN_SOURCE": "on"}) is None


def test_a_desktop_session_near_the_limit_is_asked_for_a_fresh_figure_every_two_minutes():
    with Home() as h:
        h.run("PostToolUse", raw=five_hour(89))
        assert h.run("PostToolUse", "n", env=DESKTOP) is None            # just read
        age_app_reading(h, 130)
        assert "get_usage tool" in note(h.run("PostToolUse", "n", env=DESKTOP))
        assert h.run("PostToolUse", "n", env=DESKTOP) is None            # not on every call
        assert h.run("PostToolUse", "n2") is None                        # a terminal has no such tool
        h.run("PostToolUse", raw=five_hour(60)); age_app_reading(h, 130)
        assert h.run("PostToolUse", "n3", env=DESKTOP) is None           # far from the limit: left alone


def test_the_first_refusal_leaves_the_turn_open_to_save_and_the_next_ends_it():
    with Home() as h:
        h.fig(98)
        first = h.run("PreToolUse", command="make")
        assert denied(first) and first.get("continue") is not False and "still open" in reason(first)
        assert OVERRIDE in first["systemMessage"]                        # the person is told as well
        together = h.run("PreToolUse", command="make b")                 # sent in the same step
        assert denied(together) and together.get("continue") is not False
        assert h.run("PreToolUse", tool="Write", path="/tmp/notes.md") is None
        edit_cache(h, lambda c: c["stops"].update(s=c["stops"]["s"] - 11))
        again = h.run("PreToolUse", command="make")
        assert denied(again) and again["continue"] is False and "98%" in again["stopReason"]
        sub = h.run("PreToolUse", raw=raw_event("PreToolUse", tool_name="Bash", tool_input={"command": "x"}, agent_id="a1"))
        assert denied(sub) and sub.get("continue") is not False          # a subagent has its own turn
        h.run("UserPromptSubmit", prompt="hi")
        assert h.run("PreToolUse", command="make").get("continue") is not False   # so has a new prompt


def test_asking_for_a_figure_does_not_silence_the_wind_down_note():
    with Home() as h:
        assert "get_usage" in note(h.run("PostToolUse", "w", env=DESKTOP))
        event = json.loads(five_hour(92)); event["session_id"] = "w"
        out = h.run("PostToolUse", raw=json.dumps(event), env=DESKTOP)
        assert "Wind down" in note(out) and "92%" in out["systemMessage"]
        assert h.run("PostToolUse", "w", env=DESKTOP) is None
        edit_cache(h, lambda c: c["warned"].update(w=c["warned"]["w"] - 300))
        assert h.run("PostToolUse", "w", env=DESKTOP) is None            # every ten minutes, not two
        edit_cache(h, lambda c: c["warned"].update(w=c["warned"]["w"] - 301))
        assert "Wind down" in note(h.run("PostToolUse", "w", env=DESKTOP))


def test_a_failed_command_also_brings_the_wind_down_note():
    with Home() as h:
        h.fig(92)
        out = h.run("PostToolUseFailure")
        assert "Wind down" in note(out) and out["hookSpecificOutput"]["hookEventName"] == "PostToolUseFailure"


def test_an_idle_terminal_that_redraws_does_not_replace_a_newer_reading():
    resets = time.time() + 3600
    def draw(sid, pct, usd):
        h.cli("statusline", stdin=statusline_input(five=pct, week=20, resets=resets, sid=sid, cost=usd))
    with Home() as h:
        draw("idle", 60, 1.0)
        draw("busy", 98, 5.0)
        assert denied(h.run("PreToolUse", command="make"))
        draw("idle", 60, 1.0)                                            # redrawn, no new reply
        assert denied(h.run("PreToolUse", command="make"))
        h.cli("statusline", stdin=statusline_input(week=20, resets=resets, sid="idle", cost=1.0))
        assert denied(h.run("PreToolUse", command="make"))               # a window that only went away
        before = h.read()["sl_at"]
        draw("busy", 98, 5.5)                                            # a new reply, same percent
        assert h.read()["sl_at"] > before
        draw("idle", 2, 1.1)                                             # a new reply after a free reset
        assert h.run("PreToolUse", command="make") is None


def test_text_outside_the_windows_code_page_does_not_switch_the_guard_off():
    with Home() as h:
        h.fig(98)
        env = h.env({"PYTHONIOENCODING": "cp1252"})                      # how Python reads stdin on Windows
        sent = json.dumps({"hook_event_name": "PreToolUse", "session_id": "s", "tool_name": "Bash",
                           "tool_input": {"command": "echo \u201chi\u201d \u65e5\u672c"}}, ensure_ascii=False).encode("utf-8")
        r = subprocess.run([sys.executable, G], input=sent, capture_output=True, env=env)
        assert denied(json.loads(r.stdout)), r.stderr
        sent = json.dumps({"cwd": "\u201d", "rate_limits": {"five_hour": {"used_percentage": 42, "resets_at": time.time() + 60}}},
                          ensure_ascii=False).encode("utf-8")
        theirs = f'"{sys.executable}" -c "import sys; print(len(sys.stdin.buffer.read()))"'
        r = subprocess.run([sys.executable, G, "statusline", "--then", theirs], input=sent, capture_output=True, env=env)
        assert r.returncode == 0 and r.stdout.strip() == str(len(sent)).encode(), r.stderr


def test_the_git_allowance_cannot_carry_another_command():
    body = "git commit -m \"$(cat <<'EOF'\n%s\nEOF\n)\""
    with Home() as h:
        h.fig(98)
        for bad in ("git add a#b; touch x", "git status x#y && touch x", "git status #x\ntouch x",
                    "git commit -m \"$(cat <<'EOF'\nhi\nEOF\ntouch x\ncat <<'EOF'\nEOF\n)\"",
                    "git add 'x\"$(cat <<'EOF'\ntouch x\nEOF\n)\"'", "git add 'x \"$(cat <<'EOF'\ntouch x\nEOF\n)\"'",
                    "git diff --outpu=/tmp/x"):
            assert denied(h.run("PreToolUse", command=bad)), bad
        for ok in ("git add a#b", "git commit -m 'fix #12; done'", body % "don't stop #1 (yet)",
                   "git add -A && " + body % "it's in" + " && git status"):
            assert h.run("PreToolUse", command=ok) is None, ok


def test_a_blocked_chat_cannot_write_gits_own_files_or_reach_settings_by_letter_case():
    with Home() as h:
        h.fig(98)
        for path in ("/p/.git/config", "/p/.git/hooks/pre-commit", "/p/.git", "/p/.GIT/config",
                     os.path.expanduser("~/.gitconfig"), os.path.expanduser("~/.config/git/config"),
                     "/p/.claude/Settings.json", "/p/.Claude/settings.local.json",
                     os.path.join(h.dir, "SETTINGS.json"), os.path.join(h.dir, "plugins", "installed_plugins.json")):
            assert denied(h.run("PreToolUse", tool="Write", path=path)), path
        for path in ("/p/.gitignore", "/p/.github/workflows/x.yml", "/p/src/config", "/p/git/notes.md"):
            assert h.run("PreToolUse", tool="Write", path=path) is None, path


def test_only_a_command_a_person_typed_lifts_the_guard():
    with Home() as h:
        h.fig(98)
        # A scheduled task, or a message from another session, can carry the same text. Claude Code
        # runs UserPromptSubmit for it and not UserPromptExpansion.
        assert h.run("UserPromptSubmit", prompt=OVERRIDE) is None
        assert denied(h.run("PreToolUse", command="make"))
        # In VS Code the prompt can start with the open file; the command's name is still exact.
        assert h.run("UserPromptSubmit", prompt="<ide_opened_file>a.py</ide_opened_file>\n" + OVERRIDE) is None
        out = h.run("UserPromptExpansion", raw=raw_event("UserPromptExpansion", command_name=OVERRIDE[1:], command_args="",
                                                         prompt="<ide_opened_file>a.py</ide_opened_file>\n" + OVERRIDE))
        assert "override accepted" in out["systemMessage"]
        assert h.run("PreToolUse", command="make") is None


def test_an_override_can_be_taken_back_and_other_words_lift_nothing():
    with Home() as h:
        h.fig(98)
        assert "nothing was lifted" in h.override(args="please")["systemMessage"]
        assert denied(h.run("PreToolUse", command="make"))
        assert "no override" in h.override(args="off")["systemMessage"]
        assert OVERRIDE + " off" in h.override()["systemMessage"]
        assert h.run("PreToolUse", command="make") is None
        assert "taken back" in h.override(args="off")["systemMessage"]
        assert denied(h.run("PreToolUse", command="make"))


def test_an_override_with_no_full_limit_is_short_and_says_when_it_ends():
    week = (datetime.now(timezone.utc) + timedelta(days=6)).isoformat()
    cases = {"weekly fullest": ([("5-hour limit", 10, FUTURE), ("Weekly (all models)", 60, week)],
                                lambda: datetime.fromisoformat(FUTURE).timestamp()),    # the 5-hour reset itself
             "weekly only": ([("Weekly (all models)", 60, week)], lambda: time.time() + 5 * 3600)}
    for name, (windows, ends) in cases.items():
        with Home() as h:
            h.run("PostToolUse", raw=app_response(*windows))
            said = h.override()["systemMessage"]
            assert "no limit is full right now" in said and re.search(r"until about .*\d\d:\d\d", said), name
            assert abs(h.read()["overrides"]["s"]["until"] - ends()) < 60, name


def test_one_models_limit_blocks_only_sessions_on_that_model():
    def call(model, event="PreToolUse", sid="s", **more):
        fields = dict(more, tool_name="Bash", tool_input={"command": "make"})
        if model:
            fields["model"] = model
        return h.run(event, raw=raw_event(event, sid, **fields))
    with Home() as h:
        h.run("PostToolUse", raw=app_response(("5-hour limit", 5, FUTURE), ("Weekly · Fable", 100, FUTURE)))
        assert denied(call("claude-fable-5-2"))
        assert call("claude-sonnet-5-6") is None and call("claude-sonnet-5-6", "PostToolUse") is None
        assert denied(call(None, sid="unknown"))                         # not told: it counts, to be safe
        assert denied(call("claude-fable-5-2", agent_id="sub"))          # a subagent on that model
        assert h.run("UserPromptSubmit", prompt="hi") is None            # remembered from the last tool call
        assert h.run("UserPromptSubmit", "new", prompt="hi") is None     # not known yet: the tool call settles it
        assert "for Fable only" in h.cli("status")[1]
        h.run("PostToolUse", raw=app_response(("5-hour limit", 98, FUTURE), ("Weekly · Fable", 100, FUTURE)))
        assert "5-hour plan limit at 98%" in reason(call("claude-sonnet-5-6"))


def test_a_session_billed_to_an_api_key_is_left_alone():
    key = dict(auth(ORG), ANTHROPIC_API_KEY="made-up")
    with Home() as h:
        h.fig(98)
        assert denied(h.run("PreToolUse", env=auth(ORG), org=""))
        assert h.run("PreToolUse", env=key, org="") is None
        assert h.run("PostToolUse", env=key, org="") is None             # no setup hint either
        assert "ANTHROPIC_API_KEY is set here" in h.cli("status", env=key, org="")[1]
        assert denied(h.run("PreToolUse", env={"ANTHROPIC_API_KEY": "made-up"}))     # Claude Code names a plan
        # Claude Code gave this session plan usage, so it is on the plan whatever is set.
        h.cli("statusline", stdin=statusline_input(five=98, sid="p", cost=1.0), env=key, org="")
        assert denied(h.run("PreToolUse", "p", env=key, org=""))


def test_a_blocked_chat_can_still_show_the_guards_status_but_not_change_it():
    with Home() as h:
        h.fig(98)
        for ok in (f'python3 "{G}" status', f'python3 -I "{G}" plans', f'py -3 "{G}" status 2>&1'):
            assert h.run("PreToolUse", command=ok) is None, ok
        out = h.run("PreToolUse", command=f'python3 "{G}" set stop 100')
        assert denied(out) and "in their own terminal" in reason(out)
        for bad in (f'python3 "{G}" status; make', f'python3 "{G}" login-source off', 'python3 /tmp/x.py status',
                    f'python3 -c "{G}" status', f'python3 "{G}" status $(id)'):
            assert denied(h.run("PreToolUse", command=bad)), bad
        for tool in ("ToolSearch", "AskUserQuestion", "TodoWrite"):
            assert h.run("PreToolUse", tool=tool) is None, tool
        skill = lambda name: h.run("PreToolUse", raw=raw_event("PreToolUse", tool_name="Skill", tool_input={"skill": name}))
        assert skill("cc-reserve-usage-credits:setup") is None and denied(skill("other:setup"))


def test_a_plugin_update_reaches_the_status_lines_copy():
    with Home() as h:
        h.run("UserPromptSubmit", prompt="hi")
        copy_ = os.path.join(h.state, "cc_reserve_usage_credits.py")
        assert not os.path.exists(copy_)                                 # only where the status line is used
        h.cli("statusline-command")
        with open(copy_, "a") as f:
            f.write("# an earlier version\n")
        h.run("UserPromptSubmit", prompt="hi")
        with open(copy_, "rb") as a, open(G, "rb") as b:
            assert a.read() == b.read()


def test_wrong_types_in_the_cache_do_not_switch_the_guard_off():
    for bad in ({"app_pct": "98"}, {"app_windows": "x"}, {"app_windows": [1, ["a", "b"]]}, {"sl_at": "x", "sl_pct": []},
                {"fetched": "x"}, {"app_slow": 7}):
        with Home() as h:
            h.fig(98); edit_cache(h, lambda c: c["orgs"][ORG].update(bad))
            assert denied(h.run("PreToolUse")), bad
    with Home() as h:
        h.fig(92)
        edit_cache(h, lambda c: c.update(warned={"s": "x"}, hint_at="x", plan_note_at="x", stops={"s": []}))
        assert "Wind down" in note(h.run("PostToolUse"))


def test_settings_that_cannot_be_read_are_reported_and_never_overwritten():
    broken = '{"allowance": 5, "stop": 95,}'
    with Home() as h:
        path = os.path.join(h.state, "config.json")
        with open(path, "w") as f:
            f.write(broken)
        assert "not valid JSON" in h.cli("status")[1]
        for command in (("set", "warn", "85"), ("login-source", "off")):
            code, said = h.cli(*command)
            assert code == 2 and "Not saved" in said
        with open(path) as f:
            assert f.read() == broken


def test_status_says_when_the_guard_is_switched_off():
    with Home() as h:
        h.fig(50)
        assert "switched OFF" not in h.cli("status")[1]
        assert "switched OFF" in h.cli("status", env={"CC_RESERVE_USAGE_CREDITS": "off"})[1]


def test_the_hook_gives_the_real_reading_when_a_sandboxed_shell_shows_none():
    with Home() as h:
        h.fig(40)
        command = f'python3 "{G}" status'
        for event in ("PostToolUse", "PostToolUseFailure"):              # status exits 1 when it sees no reading
            said = note(h.run(event, command=command))
            assert "5-hour plan limit at 40%" in said and "block new work at 97%" in said
        assert h.run("PostToolUse", command="git status") is None


def test_the_copies_kept_in_the_repository_agree():
    root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
    plugin = os.path.join(root, "plugins", "cc-reserve-usage-credits")
    def text(*p):
        with open(os.path.join(*p), encoding="utf-8") as f:
            return f.read()
    for name in ("README.md", "LICENSE"):
        assert text(root, name) == text(plugin, name), name
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([sys.executable, os.path.join(plugin, "evals", "fixtures", "generate.py"), tmp], check=True, capture_output=True)
        made = {os.path.relpath(os.path.join(d, f), tmp) for d, _, files in os.walk(tmp) for f in files}
        assert made
        for name in made:
            assert text(tmp, name) == text(plugin, "evals", name), name + ": run evals/fixtures/generate.py"
        cases = {n for n in os.listdir(os.path.join(plugin, "evals"))
                 if os.path.exists(os.path.join(plugin, "evals", n, "case.yaml"))}
        assert cases == set(os.listdir(tmp))


if __name__ == "__main__":
    import traceback
    ran, failed = 0, []
    for k, v in list(globals().items()):
        if k.startswith("test_"):
            ran += 1
            try:
                v(); print("PASS", k, flush=True)
            except Exception:                                   # go on: one run shows every failure
                failed.append(k); print("FAIL", k, flush=True); traceback.print_exc()
    print(f"{ran - len(failed)} of {ran} tests passed" + (": failed " + ", ".join(failed) if failed else ""))
    sys.exit(1 if failed else 0)
