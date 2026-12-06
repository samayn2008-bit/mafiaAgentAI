# AI Mafia
Two-person autonomous Mafia project. Person 1 owns agent intelligence; Person 2 owns orchestration. See [architecture](docs/architecture.md), [project context](docs/context.md), and [milestones](docs/milestones.md).

## Backend
From repository root:
```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e './backend[dev]'
cd backend
../.venv/bin/python -m pytest
../.venv/bin/python -m app.experiments.runner
```
The runner requires no API key, outputs a winner and saves a public replay under backend/data/replays. It uses deterministic mock decisions, not LLM intelligence. Canonical/private logs are not persisted by default. To launch the health API from root: `bash scripts/run_backend.sh`; visit http://127.0.0.1:8000/health.

## Frontend
```sh
cd frontend
npm install
npm run dev
```
`npm run dev` starts both the Python backend and Vite; install the backend dependencies above once first. Open the local URL printed by Vite (usually http://127.0.0.1:5173). Start Game opens the table and live round-by-round transcript, with an optional private Mafia view. Procedural agents need no model API key. `npm run build` checks TypeScript and builds the frontend.

To use Gemini-generated dialogue, install the optional client with `.venv/bin/python -m pip install -e './backend[gemini]'`, then export `MODEL_PROVIDER=gemini`, `MODEL_API_KEY` and `MODEL_NAME` in the same terminal before running `cd frontend && npm run dev`. The key stays in your shell environment and is never sent to the frontend. Leave `MODEL_PROVIDER` unset for the offline procedural mode.

## Working together
Review the proposed contracts together before integration. Use separate feature branches and peer-reviewed PRs. Keep keys in backend/.env (ignored); .env.example documents optional provider fields. No provider is integrated yet. Never commit restricted game logs. See AGENTS.md for operational boundaries.

### One-command local development

From `frontend`, run `npm run dev` to start both the backend and frontend. The launcher waits for backend readiness and Ctrl+C stops both servers. It uses the root `.venv` described above; no model API key is needed for procedural games. Restart the command after backend code changes. Use `npm run dev:frontend` only if you are managing the backend separately.
