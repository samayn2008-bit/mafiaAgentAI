import { lazy, Suspense } from 'react';
import type { CastMember, ScriptEvent } from '../../services/api';
const MafiaScene = lazy(() => import('./MafiaScene'));
export const seatColors = ['#718fa9','#bc8a68','#8a9a75','#9e7a9f','#c4a45e','#ae716b','#6a9a99','#8b89ac'];
export default function PlaybackTable({ cast, eliminated, votes, phase, current, privateView, mafiaIds, focus }: {
  cast: CastMember[]; eliminated: Set<string>; votes: Record<string, number>; phase: string;
  current?: ScriptEvent; privateView: boolean; mafiaIds: string[]; focus: boolean;
}) {
  const roleColor = current?.type === 'DOCTOR_PROTECTED' ? '#ffffff' : current?.type === 'INVESTIGATION_RESULT' ? '#369cff' : undefined;
  const speaking = !!roleColor || current?.type === 'AGENT_SPEECH' || current?.type === 'MAFIA_SPEECH';
  const actor = current?.payload.agent_id;
  const speaker = speaking ? cast.findIndex(p => p.agent_id === actor) : -1;
  const night = !!roleColor || privateView || phase === 'night';
  const name = (id?: string) => cast.find(p => p.agent_id === id)?.name ?? id ?? '';
  let caption = phase === 'night' ? 'The town sleeps. Night actions are underway.' : 'The table is listening.';
  if (speaking) caption = current?.payload.text ?? caption;
  else if (current?.type === 'VOTE_CAST') caption = `${name(actor)} votes for ${name(current.payload.target_agent_id)}.`;
  else if (current?.type === 'PLAYER_ELIMINATED') caption = `${name(actor)} has been eliminated.`;
  else if (current?.type === 'MAFIA_TARGET_RESOLVED') caption = `The Mafia chooses ${name(current.payload.target_agent_id)}.`;
  else if (current?.type === 'GAME_ENDED') caption = current.payload.winner === 'town' ? 'The town wins.' : 'The Mafia wins.';
  else if (privateView) caption = 'Only the Mafia can hear this conversation.';
  return <section className={`playback-table ${night ? 'is-night' : ''}`} aria-label="Table synchronized with the selected script event">
    <div className="playback-scene"><Suspense fallback={<div className="scene-fallback">Setting the table…</div>}><MafiaScene
      roleColor={roleColor} speaker={speaker} night={night} voting={current?.type === 'VOTE_CAST'} focus={focus}
      cast={cast.map((p, i) => ({name:p.name,color:seatColors[i % seatColors.length],alive:!eliminated.has(p.agent_id),
        muted:night && (roleColor ? p.agent_id !== actor : !privateView || !mafiaIds.includes(p.agent_id)),voting:current?.type === 'VOTE_CAST' && p.agent_id === actor}))}
      privateView={privateView}/></Suspense></div>
    <div className="playback-cast" aria-label="Player status and votes">{cast.map((p,i) => <div key={p.agent_id}
      className={`${eliminated.has(p.agent_id) ? 'is-out' : ''} ${speaker === i ? 'is-speaking' : ''} ${night && (roleColor ? p.agent_id !== actor : !privateView || !mafiaIds.includes(p.agent_id)) ? 'is-muted' : ''}`}>
      <span className="seat-dot" style={{background:seatColors[i % seatColors.length]}}/>
      <span>{p.name}<small>{eliminated.has(p.agent_id) ? 'Eliminated' : speaker === i ? 'Speaking' : privateView ? mafiaIds.includes(p.agent_id) ? 'Private channel' : 'Eyes closed' : night ? 'Eyes closed' : 'Alive'}</small></span>
      {!privateView && votes[p.agent_id] ? <b aria-label={`${votes[p.agent_id]} votes`}>{votes[p.agent_id]} {votes[p.agent_id] === 1 ? 'vote' : 'votes'}</b> : null}
    </div>)}</div>
    <div className="playback-subtitle"><strong>{speaking ? name(actor) : privateView ? 'Private Mafia channel' : 'The narrator'}</strong><p>{caption}</p></div>
  </section>;
}
