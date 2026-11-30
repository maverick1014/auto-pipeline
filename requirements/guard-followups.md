# guard-followups: logic fixes found in the reviews of model-floor and board-fast-lane

Owner, 2026-11-30: approved the batch. Source: agent_ideas.txt lines "model-floor follow-ups (review of d6f4bdf)", "(re-check at aabfdc1)", "board-fast-lane follow-ups (review of 24f1f5a)". Text-only items belong to task text-cleanup.

## Rules

B6 (model-floor: bin/agent_model.py, bin/agent_guard.py, bin/agent_checks.py `model ok`)
1. The MODEL OK record is per session: `<git common dir>/agent_model_ok_<session id>.json`. A model change in another session never ends it. The hook ends only the record of its own session. `model ok` takes the session from CLAUDE_CODE_SESSION_ID and stores that session's model; with no session id it refuses (no fallback to the newest agent_model_* file). The guard reads the record of the payload's session id. `model check` (a receiving agent, no access to the sender's session id) accepts a record of any session that holds for the model. An old `agent_model_ok.json` is not read.
2. The header refusal blocks only in guard mode `on`. In mode `record` (the rollback mode, never blocked) the same text is a one-line warning and the call goes through.
3. Freshness: the hook stores the minute of a seen model change in the session's seen file (`changed`). `model ok` refuses owner words typed before that minute ("older prompt"; the typed minute is the one agent-owner-order.sh verify prints; `--time` picks the prompt). No `changed` stored (no change seen): no check.
4. A record never comes back: the hook ends the record at ANY change of the model name between two prompts (a bare `sonnet` -> `sonnet-5.5` too), and reads the assistant models since the last prompt (the hook stores the transcript size): a different model in between (sonnet -> opus -> sonnet with no prompt between) is a change: MODEL CHANGED prints the path, BELOW FLOOR prints again, the record ends.

B7 (board-fast-lane: bin/agent_guard.py)
5. `agent_known_agents.jsonl` is pruned when written: over 200 lines, keep the lines of open tasks; still over 200, keep the last 200.
6. `first_stage` runs `agent-file.sh` with CLAUDE_PROJECT_DIR = the main repo, so a session whose cwd is in another repo stages the right todo file.
7. `record_resume` catches KeyError and TypeError too: a bad record in the known-agents file writes nothing and warns nothing.

## Examples (failing tests first)

1. Session a goes opus -> sonnet and says "intended"; session b (same repo) goes opus -> fable. `model check sonnet-5.5` still passes.
2. `model ok` with no CLAUDE_CODE_SESSION_ID stores nothing and exits 1, even when another session's seen file exists.
3. A record of another session does not let the main manager (session s1) send a below-floor header.
4. Guard mode `record`, header `[opus-5.5 ..]` on Sonnet: exit 0 and one warning line; mode `on`: refused as before.
5. The hook saw the change at 16:00; the owner words typed 15:50 are refused; typed 16:10 accepted.
6. Record for sonnet; the transcript shows sonnet, opus, sonnet before the next prompt: MODEL CHANGED + BELOW FLOOR, `model check sonnet-5.5` fails. A bare `sonnet` seen file then `claude-sonnet-5-5`: the record ends.
7. 250 known-agent lines (200 for closed tasks) and a new launch: the file is at most 200 lines, the open task's lines stay.
8. Hook cwd in another repo (CLAUDE_PROJECT_DIR set to it): the deputy launch still writes the first stage into the main repo's todo.
9. A known-agents line with no `task`: SendMessage to it exits 0 with empty stderr.

## Defaults (decided, no questions)

- `model check` is any-session (receivers cannot know the sender's session). N = 200. A rewrite of the known-agents file may lose a line appended in the same instant (it only helps resume tracking).
