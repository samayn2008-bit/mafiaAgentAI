# Autonomous backend game: implementation and review notes

Implemented 2026-12-04. Shared contract and P1 integration changes are prepared for teammate review; they have not been reviewed or committed.

## Run it

From the repository root:

```sh
cd backend
../.venv/bin/python -m app.experiments.persona_demo --players 8 --provider mock --seed 7
```

This creates eight independent P1 agents from `data/personalities.json`, each with its own memory, beliefs, personality and policy. It prints only the public transcript. The mock provider generates template speech; personality-based strategy and memory still operate. Use `--players 5` for the smaller development game. Change `--seed` to change role and persona assignments reproducibly.

Optional public replay:

```sh
../.venv/bin/python -m app.experiments.persona_demo --players 8 --provider mock --seed 7 --out data/replays/personas.public.jsonl
```

For hosted dialogue, use the existing Gemini or Anthropic adapter with its SDK installed and `MODEL_API_KEY` and `MODEL_NAME` exported in the shell, then choose `--provider gemini` or `--provider anthropic`. The command does not automatically load `.env`. No hosted-provider request was made during verification. Model failures use template dialogue; orchestrator action failures use a legal deterministic fallback. The demo reports provider failures and fallback actions, so completing a game alone does not establish that hosted dialogue succeeded.

## Rules

- Five players: one Mafia, one Detective, three Citizens. Eight players: two Mafia, one Detective, five Citizens.
- Night first. If more than one Mafia survives, a bounded private planning phase occurs before night actions. `mafia_discussion_turns_per_player` defaults to one and can be zero to disable it.
- Each Mafia proposes a target through private speech. The agent's policy considers this round's teammate proposals according to its loyalty trait. Each Mafia then submits its own night choice. Choices stay private to their author until resolved; only the team sees the collective result.
- Highest Mafia vote count wins; ties use seeded random choice. Exactly one night kill is applied at dawn.
- The Detective investigates before the night kill, including on a night when the Detective is killed. Only that Detective receives the result.
- Each living player gets the configured number of discussion turns. The first speaker rotates each round. Votes follow a fixed order and are public immediately; later voters can observe earlier votes.
- Highest daytime vote count is eliminated; ties select the lowest agent ID. No abstentions or self-targets. Mafia cannot kill Mafia teammates.
- Roles stay hidden on elimination by default. Town wins when no Mafia remain; Mafia wins at parity or majority. Wins are checked at dawn and after daytime elimination.

## File responsibilities

`game_engine.py` owns roles, phase/round changes, elimination, action-slot tracking, win detection and canonical events. It copies configuration and emitted payloads, enforces transitions, and rejects duplicate phase eliminations.

`orchestrator.py` coordinates agents and calls handlers. It validates the complete agent roster, timeout, returned schema and action permissions. Cancellation propagates. Ended games can be queried again without repeating events. A cancelled/partial game cannot be restarted automatically; durable recovery is not implemented.

`tool_registry.py` is the common source of role/phase/target permissions for observations and handlers. Unknown players receive explicit errors; dead players and finished games have no actions or targets.

`tools/speak.py`, `vote.py`, `investigate.py`, and `role_action.py` apply the corresponding validated action. Actions claim a unique round/phase/actor/pass slot. Ballots and resolutions are recorded as events; repeat submissions or resolutions fail.

`observation_builder.py` builds detached observations and retains the private payload fields consumed by P1 while adding event metadata. `communication.py` returns detached public/recipient views and never inspector events. `turn_manager.py` provides bounded living-player schedules. `win_conditions.py` remains pure rule logic.

## Shared contract changes for Person 1 review

- `Phase.MAFIA_DISCUSSION = "mafia_discussion"` is an internal phase; it is not emitted as a public phase-change event. This avoids explicitly publishing whether multiple Mafia survive.
- `AgentObservation.channel` defaults to `"public"`, with `"mafia"` used only for authorized Mafia planning observations.
- `GameConfig.mafia_discussion_turns_per_player` accepts 0–3. `GameConfig.for_players(5|8, ...)` constructs supported role rosters. Existing five-player defaults remain supported.
- Private message dictionaries retain fields such as `is_mafia`, adding authoritative `type`, `event_id`, `round_number`, and `phase`. `mafia_team` remains the existing synthetic message.
- Public speech includes optional `target_agent_id`, interpreted as the subject of that speech. Private planning requires a target and uses it as the structured proposal; generated prose cannot change that target.
- New private event types: `MAFIA_SPEECH`, `MAFIA_TARGET_CHOSEN`, `MAFIA_TARGET_RESOLVED`. These cannot be emitted as public events by the engine. Investigation results likewise require private Detective recipients. Diagnostics are inspector-only.
- Public event IDs may have gaps because the canonical sequence also contains private events. Filtering preserves IDs and ordering. This does not hide all timing or event-count side channels; live streaming is not implemented.

## P1 integration

The policy handles private planning and combines threat scores with teammate proposals. Memory stores those proposals separately from public accusations. Private event IDs/rounds are retained. Prompts explicitly distinguish private planning from public speech, and private planning text is excluded from public speech prompts. Public speech keeps the existing role-disclosure guard. That guard remains heuristic, not a proof of secrecy for arbitrary LLM-generated text; players can still make permitted role claims and deductions.

Strategic decisions remain personality-driven Python policies. The existing LLM adapter verbalizes the plan. The orchestrator never grants an agent access to `GameState` or permission to mutate canonical state.

## Verification and boundaries

Run the backend suite with `../.venv/bin/python -m pytest -q` from `backend`. It covers both rosters across seeds, the actual eight-persona roster, private coordination affecting choice, faulty/slow/mutating agents, cancellation, duplicate actions, role/phase permissions, deterministic ties, detached observations, privacy and public replay round trips. The original mock runner remains usable.

This is an in-process backend simulation. Frontend/API/WebSocket wiring, Inspector authorization/UI, durable restart/snapshots, runtime persona creation and new role variants remain separate work. The generic event store can persist whichever events its trusted caller supplies; public callers must use `visible_events(events)` as the runners do. Typed event payload unions and replay-based authoritative state reconstruction are not implemented. Existing `docs/context.md` remains the longer-term plan.
