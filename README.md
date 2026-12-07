# AI Mafia

AI Mafia is a spectator game: eight characters with different personalities play Mafia while you watch the table and follow the round-by-round script.

## Clone and start

You need Git, Python 3, and Node.js with npm installed.

```sh
git clone https://github.com/AlDanial/ai-mafia.git
cd ai-mafia
python3 -m venv .venv
.venv/bin/python -m pip install -e './backend[dev]'
npm install --prefix frontend
cd frontend
npm run dev
```

Use the clone URL for your repository if it differs from the example above. Open the local address printed by Vite, usually http://127.0.0.1:5173. The command starts both the backend and frontend; press **Ctrl+C** to stop them. On later runs, start at `cd ai-mafia/frontend` and run `npm run dev`.

## How to play

- Explore the characters, optionally choose two Mafia, then start a game. 
- The backend runs the game and supplies events to the browser, which presents the dialogue, night actions, votes, eliminations, and results. 
- Mafia and other private night details are only included in the spectator view for the person watching that game.

- By default, the agents use offline, rule-based decisions and composed dialogue; no model key is needed. 
- Gemini can optionally generate dialogue when configured on the backend with `MODEL_PROVIDER=gemini`, `MODEL_API_KEY`, and `MODEL_NAME`. Keep the key out of frontend code and Git. Even in model mode, the game engine validates actions and controls the official game state.

## Useful commands

From the repository root, run the backend checks with:

```sh
cd backend
../.venv/bin/python -m pytest
```

Build the frontend with:

```sh
cd frontend
npm run build
```
