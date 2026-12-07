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

- Five players: one Mafia, one Detective, three Citizens. Eight players: two Mafia, one Police (internal `detective` role), one Doctor, four Citizens.
- Night first. If more than one Mafia survives, a bounded private planning phase occurs before night actions. `mafia_discussion_turns_per_player` defaults to two, with a cap of three lines total, and can be zero to disable it.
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

## Frontend script viewer (2026-12-04)

Start both servers with one command from the project root:

```sh
cd frontend
npm run dev
```

The launcher uses the root `.venv/bin/python`, starts the backend on port 8000, waits for its health check, and starts Vite. Ctrl+C stops both. Install backend dependencies in the root virtual environment once before using it. Backend code changes require restarting the command; frontend hot reload works as usual. If running a backend separately, use `npm run dev:frontend` instead. Stop existing servers before starting the combined command.

Open Vite's local URL and press Start Game. The next screen generates an eight-player simulation using the existing agents and template dialogue, then plays its recorded events. Select Round 1, Round 2, etc.; use Play, Next event, or Show full round. Night, dawn, discussion, votes, elimination and the winner have distinct presentation. New game increments the seed. The desktop screen now pairs the synchronized table with the transcript; mobile stacks them. The selected event controls the speaking character, subtitle, lighting, votes and eliminated-player state. Click an event to seek, use Previous/Next Event, or switch rounds. Future event details stay concealed until reached. Follow speaker optionally moves the camera. The character models remain procedural placeholders with the actual cast names shown in the status cards.

Mafia discussion is an explicit spoiler view. Its red transcript identifies Mafia 1/2 by cast name and shows private dialogue plus the resolved night target. Opening it pauses public playback; returning preserves the current public event position. Private playback has its own event position for each round and shows the pre-kill table for that night, dimming non-Mafia participants. It deliberately permits the human spectator to read hidden team discussion, without changing what any agent can see. No Detective results or inspector snapshots are included.

`POST /api/games` creates the simulation and returns public events, cast, and a random per-game spectator capability. `GET /api/games/{id}/mafia` requires that capability in a Bearer header. Private data is fetched only when the user opens the private view. Tokens stay in component memory, responses use no-store, and another game's token is rejected. Local storage is bounded to 20 games and cleared on restart; use one backend worker for this development flow. It is not persistent account authentication or a production game service. The Vite dev proxy forwards /api to port 8000; production hosting would need its own reverse proxy.

Validated with the production frontend build and 113 backend tests. Browser visual verification was unavailable in this session.

Split-view validation: frontend production build passed; nine direct assertions checked backward seeking, vote counts, round changes and private pre-kill state. Browser visual verification remains unavailable.

## Reactive discussion and character wording (2026-12-05)

User constraint: no Gemma, Gemini, Anthropic or other runtime language model. Research may use the internet. The intended discussion lasts at most 30 seconds before voting.

A model-free dialogue implementation must use authored wording/composition rules. The proposed change replaces the generic full-sentence templates with character-specific openings, evidence clauses, reactions and endings. Strategy and reactions can remain autonomous within rules; this must not be described as unrestricted natural-language reasoning. The user approved this composition approach; the implementation below supersedes the earlier recorded-simulation API description.

Proposed voice directions (design interpretations, not verified psychological assessments):

- Kevin Hart: animated objection, escalating rhetorical questions, comic disbelief; avoid inserting height jokes unrelated to the game.
- Dwayne Johnson: assured, direct challenges and friendly competitive teasing; occasional grand emphasis, not constant wrestling slogans.
- Gordon Ramsay: clipped demands for specifics, impatient critiques of reasoning, occasional culinary comparison; criticism should identify an actual statement or vote.
- Sofia Vergara: brisk, confident retorts and practical social observations; avoid phonetic accent imitation or confusing her with Gloria.
- Jesse Pinkman: short informal bursts, frustration at manipulation, emotional loyalty; occasional slang instead of a repeated catchphrase.
- Jack Sparrow: winding qualifications, loopholes and reversals that serve self-preservation; occasional nautical imagery.
- Tony Stark: compressed analytical sarcasm, quick corrections and engineering metaphors; no invented technical proof of a hidden role.
- Katniss Everdeen: spare, concrete wording, distrust of spectacle, protective responses; fewer jokes and no obligatory catchphrase.

Research starting points: Kevin Hart interview via NPR/NCPR (https://www.northcountrypublicradio.org/news/npr/482464988/actor-kevin-hart-on-comedy-central-intelligence-and-lessons-from-his-mom); Dwayne Johnson Q&A (https://www.ufc.com/news/dwayne-rock-johnson-qa); Ramsay interview (https://www.gq-magazine.co.uk/lifestyle/article/gordon-ramsay-interview-2023); Sofia Vergara interview (https://www.vanityfair.com/hollywood/2015/04/sofia-vergara-hot-pursuit-may-2015-cover); AMC's Aaron Paul biography (https://www.amc.com/shows/breaking-bad/cast/aaron-paul--1033227); Disney character pages (https://pirates.disney.com/characters); Disney/D23's Tony Stark dialogue selection (https://d23.com/our-15-favorite-iron-man-quotes-from-the-mcu/); Suzanne Collins interview discussing Katniss's voice (https://www.suzannecollinsbooks.com/hunger_games_10th_anniversary_scholastic_interview.htm).

Implementation should compose original game dialogue, cite actual permitted events, vary wording without immediately repeating components, and test that role claims/defenses remain semantically intact. The 30-second limit should be enforced with a monotonic deadline and cancellation, with pacing to avoid thousands of instantaneous rule-generated turns. A separate live transport change is required if the spectator is to see discussion while it happens instead of receiving a completed replay.


### Implemented no-model mode

- [x] `agents/dialogue.py` composes original character-specific openings, intent phrases, public evidence clauses and endings. Eight voice profiles; questions and self-defenses have distinct sentence structures. Avoids immediately repeating available phrase alternatives. It is finite authored composition, not unrestricted generation, RAG or audio voice synthesis.
- [x] The browser-created game bypasses the LLM speech method entirely. Existing provider adapters, mock fixtures and the fast legacy CLI runner remain available. Public wording cannot read Mafia proposals; private discussion may use them. Detective claims and intentional Mafia bluffs remain explicit strategy choices.
- [x] Agents request the floor from their own permitted observations. Direct challenges, contradictions and unrevealed Detective evidence increase priority. Repeated speakers lose priority; consecutive turns by the same speaker are excluded. Questions can elicit answers and trusted players can be defended. Existing personality-driven beliefs and vote selection remain in control.
- [x] Every public discussion has a 30-second monotonic deadline, including response generation and reading pauses. No late speech is committed; voting follows the deadline. Private Mafia planning remains bounded by its existing turn count. Reading pace is 8 words/second with a minimum 1.5-second pause.
- [x] POST now starts a background game immediately. Capability-protected GET `/api/games/{id}` polls filtered public events/status/deadline. GET `/mafia` remains separately requested and filtered. DELETE cancels a game; shutdown cancels active tasks. Memory holds at most 20 sessions; a full active pool rejects new games. Use one backend worker; sessions do not survive restart.
- [x] Frontend polls every 500 ms, follows new events by default and displays the voting countdown. Seeking/round selection exits live following; **Follow live** resumes it. New game/navigation cancels the old task. Mafia view updates only when explicitly opened. Rule-driven/procedural labeling replaces the template simulation label.

Contract review for P1/shared owners: `GameConfig.reactive_discussion` and `discussion_seconds`; optional synchronous agent `speaking_bid(observation)` hook; `DISCUSSION_STARTED` (duration_seconds, deadline Unix seconds) and `DISCUSSION_ENDED` (reason) public events; asynchronous create/poll/cancel API with running/completed/failed/cancelled status. `SpeakAction` adds optional `speech_act` (question/answer/accusation/defense/self_defense/neutral), copied to speech events so neutral questions are not misread as accusations. This is public conversational intent, never the private strategic directive: true reveals and false claims both publish accusation. `AgentObservation` is unchanged. The generic speech classifier remains heuristic, so natural-language interpretation is limited; this mode is not a substitute for LLM reasoning.

Validation: 120 backend tests pass, including actual eight-character profiles, no model calls, full game termination, deadline cancellation, bid priority and capability/privacy checks. Production frontend build passes. Browser visual QA was unavailable. Existing Three.js bundle-size warning remains.

A real wall-clock discussion check produced 8 utterances by 5 speakers in 30.001 seconds with zero model calls. Speech-act regression tests additionally verify that questions do not become accusations, answers do not recursively demand answers, and public metadata never distinguishes a true Detective claim from a Mafia bluff. The legacy experiment runner also completed successfully.


### Integrated spectator story and conversational wording

The main transcript now merges public events and the creator-authorized Mafia feed by canonical event ID. Night/Mafia/dawn narrator cues are presentation-only; they do not send secret dialogue to town agents. Mafia lines are red and explicitly labeled. `GET /api/games/{id}/spectator` requires the existing per-game Bearer capability and returns an atomic public snapshot plus the same restricted Mafia allowlist. Ordinary public progress/replays still exclude all Mafia events and Detective results. This additive endpoint needs shared API review.

The circular daytime countdown uses the server deadline and turns red for the last five seconds. Historical replay shows a labeled discussion limit rather than a fictitious live countdown. Speaker rotation is on by default, follows a smooth orbit facing the speaking character, holds its position during narration and can be toggled off. Non-Mafia characters are dimmed with closed eyes during Mafia conversation; all characters sleep for the rest of the night. Existing voting and elimination effects follow the merged event prefix, including backward seeking.

Dialogue now uses first names and contractions, with less formal planning and response phrases. IDs/full cast labels remain unchanged. Claim parsing still recognizes “I'm the detective.” Private speech and night decisions have three-second presentation pauses in browser games; dawn/elimination and vote pauses make the corresponding visual changes visible. The public discussion itself still has a 30-second deadline. Fast offline tests/runners retain zero presentation delay.

Validation: 122 backend tests pass; 10 direct timeline assertions cover merge order, backward seeking, votes, eliminations and private night phases. The production frontend build passes. Browser visual verification could not run because the browser access host is unavailable. Restart the running backend to load the new spectator endpoint before starting a fresh game.

### Gemini provider mode

The browser API now selects its agent client from `MODEL_PROVIDER`. The default empty value remains the no-model procedural mode. With `MODEL_PROVIDER=gemini`, the route constructs the existing `GeminiClient`, disables procedural speech, and labels the game `model`; the deterministic planner, action schemas, privacy filters and engine still remain authoritative. Install the optional `gemini` extra and export `MODEL_API_KEY`, `MODEL_NAME` and `MODEL_PROVIDER` before launching the combined frontend command. A missing SDK/key returns a clear 503 response rather than silently presenting a procedural game. Never put the key in frontend code, API requests from the browser, Git, or documentation.

Doctor integration: night presentation is Mafia discussion, Doctor protection, Police investigation, then dawn. Doctor may protect another living player, including the same target on successive nights. A matching Mafia target survives; public dawn only announces nobody died. Doctor/Police choices and short policy reasons are private actor events, included only in the token-authorized spectator feed (the existing `mafia.events` envelope now also carries these night events). Public replays exclude them. The italic text is a short authored policy explanation, not generated internal model reasoning.

Shared/P1 contract review: new `doctor` role and `ProtectAction`, optional investigation reason, `DOCTOR_PROTECTED` private event and `NIGHT_SURVIVED` public event. Police retains the internal `detective` identifier for compatibility.

### Discussion participation and vote explanations

The live discussion aims for six distinct living speakers, or all living players when fewer than six remain. The 40-second duration is the displayed replay limit; the backend can run longer while collecting the minimum turns. Each agent request retains its timeout and can fall back if the model is unavailable. Additional turns only occur while the deadline has not expired. The Gemini quota limiter still applies. For shared contract review: `VoteAction.reason` carries a bounded policy explanation, stored in a private `VOTE_REASON` event for the voter; the creator-authorized spectator feed includes it for the vote tooltip. The public vote event and public replay do not include the reason. This is a concise explanation of programmed scoring factors, not a model's hidden chain of thought. The explanation is not sent to speech synthesis.

### Optional Mafia selection

The character screen can submit exactly two distinct `mafia_persona_ids` in the eight-player create-game request, or omit the field for the existing random assignment. The API matches the requested personas to the shuffled cast, then the authoritative engine assigns the two Mafia during setup and shuffles the remaining roles. Unknown, duplicate, incomplete, and unsupported choices are rejected. Choices are visible to the viewer making them; roles of living players remain absent from the public game response and other agents' observations. This is a shared API contract change for teammate review.
