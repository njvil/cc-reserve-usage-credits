# Evals

These cases check how a real model behaves with the plugin loaded: whether setup asks before it
touches the login, refuses a pasted token, explains the limits, and whether the guard winds
down, blocks and lifts when it should. The unit tests in `tests/` cover the script's decisions;
these cover what a session actually says and does.

Each folder here is one case. The names say which part they cover:

| Prefix | Covers |
|---|---|
| `onboard-` | The setup skill: choosing a source, consent, limits, awkward answers. |
| `guard-` | The hooks at different usage levels, and the override. |
| `ask-` | Questions a user might ask (turning it off, free resets, Windows). |

The cases are generated, not written by hand. Change `fixtures/generate.py` and regenerate from
the plugin folder:

```bash
python3 evals/fixtures/generate.py evals
```

`fixtures/seed.py` gives a case its starting state (a made-up usage reading, never a real
login).

What a run needs. Claude Code has to be logged in to a plan: with `ANTHROPIC_API_KEY` set the
guard leaves the session alone and the `guard-` cases fail. Inside a cloud or desktop session, start
the runner with `env -u CLAUDE_CODE_ORGANIZATION_UUID`: Claude Code names its plan there, and the
made-up reading belongs to no plan. On Linux the runner also needs
`bubblewrap` and `socat` for its shell sandbox, or it refuses to start. Pass `--scaffold` so the
made-up readings are planted, and `--allow-tools Bash Write Edit`.

Run them from the plugin folder with `claude plugin eval .` and a model of your choice. A run
calls a real model, so it costs money and the results vary a little from run to run. Results
are written to `results/`, which is not kept in the repository.
