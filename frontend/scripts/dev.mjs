// One local development command; no additional npm dependencies.
import { spawn } from 'node:child_process';
import { existsSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { setTimeout as delay } from 'node:timers/promises';

const frontend = fileURLToPath(new URL('../', import.meta.url));
const backend = fileURLToPath(new URL('../../backend/', import.meta.url));
const python = fileURLToPath(new URL('../../.venv/bin/python', import.meta.url));
const vite = fileURLToPath(new URL('../node_modules/vite/bin/vite.js', import.meta.url));
const children = new Set();
let stopping = false;

function stop(code = 0) {
  if (stopping) return;
  stopping = true;
  process.exitCode = code;
  for (const child of children) child.kill('SIGTERM');
  // Give uvicorn time to cancel games and close cleanly.
  const deadline = setTimeout(() => {
    for (const child of children) child.kill('SIGKILL');
  }, 5000);
  deadline.unref();
}

function start(command, args, cwd, label) {
  const child = spawn(command, args, { cwd, stdio: 'inherit' });
  children.add(child);
  child.on('error', error => {
    console.error(`${label} could not start: ${error.message}`);
    children.delete(child);
    stop(1);
  });
  child.on('exit', (code, signal) => {
    children.delete(child);
    if (!stopping) {
      console.error(`${label} stopped (${signal ?? code}). Stopping development servers.`);
      stop(code || 1);
    }
  });
  return child;
}

process.on('SIGINT', () => stop());
process.on('SIGTERM', () => stop());

if (!existsSync(python) || !existsSync(vite)) {
  console.error('Missing development dependencies. From the project root, run:\n' +
    '  python3 -m venv .venv\n  .venv/bin/python -m pip install -e "backend[dev]"\n' +
    '  npm install --prefix frontend');
  process.exitCode = 1;
} else {
  console.log('Starting AI Mafia backend on http://127.0.0.1:8000…');
  const server = start(python, ['-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', '8000'], backend, 'Backend');
  let ready = false;
  for (let attempt = 0; attempt < 100 && !stopping; attempt++) {
    await delay(200);
    try {
      const response = await fetch('http://127.0.0.1:8000/health', { signal: AbortSignal.timeout(500) });
      ready = response.ok && (await response.json()).status === 'ok';
    } catch { /* Wait for uvicorn to finish starting. */ }
    if (ready) break;
  }
  if (!stopping && ready && server.exitCode === null) {
    start(process.execPath, [vite, ...process.argv.slice(2)], frontend, 'Frontend');
  } else if (!stopping) {
    console.error('Backend did not become ready. Check the error above and whether port 8000 is already occupied.');
    stop(1);
  }
}
