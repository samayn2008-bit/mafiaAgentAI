import type { ScriptEvent } from './api';

/** Rebuild from the event prefix so seeking backward never retains future state. */
export function tableAt(events: ScriptEvent[], round: number, position: number, privateView = false) {
  const currentRound = events.filter(e => e.round_number === round && e.type !== 'GAME_STARTED');
  const prefix = events.filter(e => e.round_number < round).concat(privateView ? [] : currentRound.slice(0, position));
  const eliminated = new Set<string>();
  const votes: Record<string, number> = {};
  let phase = 'night';
  for (const e of prefix) {
    if (e.type === 'PLAYER_ELIMINATED' && e.payload.agent_id) eliminated.add(e.payload.agent_id);
    if (e.round_number === round) {
      if (e.type.startsWith('MAFIA_')) phase = 'mafia_discussion';
      if (e.type === 'PHASE_CHANGED') phase = e.payload.phase ?? phase;
      if (e.type === 'VOTE_CAST' && e.payload.target_agent_id) votes[e.payload.target_agent_id] = (votes[e.payload.target_agent_id] ?? 0) + 1;
    }
  }
  return { eliminated, votes, phase };
}

/** Merge only the creator-authorized Mafia feed; never add it to public API data. */
export function spectatorTimeline(publicEvents: ScriptEvent[], mafiaEvents: ScriptEvent[]) {
  return [...new Map([...publicEvents, ...mafiaEvents].map(e => [e.event_id, e])).values()]
    .filter(e => e.type !== 'GAME_STARTED').sort((a, b) => a.event_id - b.event_id);
}
