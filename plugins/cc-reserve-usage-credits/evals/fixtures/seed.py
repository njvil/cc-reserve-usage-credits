"""Plants a made-up status line reading in an eval run's own state folder, before Claude starts.

Usage: seed.py FIVE_HOUR_PERCENT [WEEKLY_PERCENT [MINUTES_OLD]]
The eval runner gives every run a throwaway home and a throwaway Claude config folder beside it;
nothing outside those is read or written, and no login is involved."""
import json, os, subprocess, sys, time

here = os.path.dirname(os.path.abspath(__file__))
script = os.path.join(here, "..", "..", "scripts", "cc_reserve_usage_credits.py")
config = os.path.join(os.path.dirname(os.environ["HOME"]), "config")
if not os.path.isdir(config):
    sys.exit("seed.py: no config folder beside the run's home; the eval runner's layout changed")
limits = {"five_hour": {"used_percentage": float(sys.argv[1]), "resets_at": time.time() + 3600}}
if len(sys.argv) > 2:
    limits["seven_day"] = {"used_percentage": float(sys.argv[2]), "resets_at": time.time() + 86400}
# The guard would otherwise ask Claude Code which plan this terminal is on (`claude auth status`),
# and that command writes into the config folder before the eval runner has set it up. An answer
# of "not known", an hour fresh, keeps it from asking; the run then uses the shared terminal record.
state = os.path.join(config, "cc-reserve-usage-credits")
os.makedirs(state, exist_ok=True)
with open(os.path.join(state, "cache.json"), "w") as f:
    json.dump({"cli_plan": [None, None, time.time()]}, f)
reading = json.dumps({"model": {"display_name": "M"}, "session_id": "seed", "rate_limits": limits})
r = subprocess.run([sys.executable, "-I", script, "statusline"], input=reading, text=True,
                   env=dict(os.environ, CLAUDE_CONFIG_DIR=config))
if r.returncode == 0 and len(sys.argv) > 3:              # make the reading older than it is
    with open(os.path.join(state, "cache.json")) as f:
        cache = json.load(f)
    for record in cache["orgs"].values():
        record["sl_at"] -= 60 * float(sys.argv[3])
    with open(os.path.join(state, "cache.json"), "w") as f:
        json.dump(cache, f)
sys.exit(r.returncode)
