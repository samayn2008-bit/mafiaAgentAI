export type ScriptEvent = {
  event_id: number; round_number: number; type: string; phase: string;
  payload: { is_mafia?: boolean; role?: string; agent_id?: string; target_agent_id?: string; text?: string; reason?: string;
    duration_seconds?: number; deadline?: number; phase?: string; winner?: string; eliminated_agent_id?: string; tally?: Record<string, number> };
};
export type CastMember = { agent_id: string; name: string };
export type GameScript = { game_id: string; seed: number; cast: CastMember[]; mode: string; model_fallbacks?: number;
  status: "running" | "completed" | "failed" | "cancelled"; discussion_deadline: number | null;
  events: ScriptEvent[]; spectator_token: string };
export type MafiaScript = { members: (CastMember & { label: string })[]; events: ScriptEvent[] };
class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}
async function request<T>(url: string, init: RequestInit): Promise<T> {
  const response = await fetch(url, init);
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new ApiError(response.status, typeof body.detail === 'string' ? body.detail : 'The game server could not complete this request.');
  }
  return response.json();
}
export async function createGame(seed: number, signal: AbortSignal, mafiaPersonaIds: string[] = []) {
  const game = await request<GameScript & { rules_version?: string }>('/api/games', { method: 'POST', signal,
    headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ players: 8, seed, ...(mafiaPersonaIds.length ? { mafia_persona_ids: mafiaPersonaIds } : {}) }) });
  if (game.rules_version !== 'doctor-police-v1') {
    await cancelGame(game);
    throw new Error('The backend is running older rules without Doctor/Police night turns. Stop npm run dev, restart it, then start a new game.');
  }
  return game;
}
export function fetchMafia(game: GameScript, signal: AbortSignal) {
  return request<MafiaScript>(`/api/games/${game.game_id}/mafia`, {
    signal, headers: { Authorization: `Bearer ${game.spectator_token}` }, cache: 'no-store',
  });
}

export function fetchProgress(game: GameScript, signal: AbortSignal) {
  return request<Omit<GameScript, 'spectator_token'>>(`/api/games/${game.game_id}`, {
    signal, headers: { Authorization: `Bearer ${game.spectator_token}` }, cache: 'no-store',
  });
}
export function cancelGame(game: GameScript) {
  return fetch(`/api/games/${game.game_id}`, { method: 'DELETE', keepalive: true,
    headers: { Authorization: `Bearer ${game.spectator_token}` } });
}

export async function fetchSpectator(game: GameScript, signal: AbortSignal) {
  try {
    return await request<Omit<GameScript, 'spectator_token'> & { mafia: MafiaScript }>(`/api/games/${game.game_id}/spectator`, {
      signal, headers: { Authorization: `Bearer ${game.spectator_token}` }, cache: 'no-store',
    });
  } catch (error) {
    // A still-running previous backend has the separate feeds but not /spectator.
    // Preserve authorization: never fall back on 403 or any non-404 failure.
    if (!(error instanceof ApiError) || error.status !== 404) throw error;
    const [progress, mafia] = await Promise.all([fetchProgress(game, signal), fetchMafia(game, signal)]);
    return { ...progress, mafia };
  }
}
