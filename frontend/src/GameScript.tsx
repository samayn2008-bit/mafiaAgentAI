import { useEffect, useMemo, useRef, useState } from 'react';
import PlaybackTable from './components/scene/PlaybackTable';
import { spectatorTimeline, tableAt } from './services/playback';
import { createGame, fetchSpectator, cancelGame, type GameScript as Script, type MafiaScript, type ScriptEvent } from './services/api';
import './script.css';
const phaseNames: Record<string, string> = { mafia_discussion: 'Only the Mafia is awake', night: 'Night falls', dawn_announcement: 'Dawn', day_discussion: 'The discussion', voting: 'The vote', vote_resolution: 'The verdict', game_ended: 'Game over' };

export default function GameScript({ onBack }: { onBack: () => void }) {
  const [live, setLive] = useState(false);
  const [now, setNow] = useState(Date.now());
  const [connectionError, setConnectionError] = useState('');
  const [seed, setSeed] = useState(7);
  const [game, setGame] = useState<Script | null>(null);
  const [error, setError] = useState('');
  const [retry, setRetry] = useState(0);
  const [round, setRound] = useState(1);
  const [shown, setShown] = useState(1);
  const [speed, setSpeed] = useState(2.5);
  const [eventElapsed, setEventElapsed] = useState(0);
  const [speedOpen, setSpeedOpen] = useState(false);
  const [mafia, setMafia] = useState<MafiaScript | null>(null);
  const [focus, setFocus] = useState(true);
  const end = useRef<HTMLDivElement>(null);
  const timeline = useMemo(() => spectatorTimeline(game?.events ?? [], mafia?.events ?? []), [game?.events, mafia?.events]);

  useEffect(() => {
    const controller = new AbortController();
    setGame(null); setError(''); setMafia(null);
    setRound(1); setShown(1); setLive(false); setConnectionError('');
    let created: Script | null = null;
    createGame(seed, new AbortController().signal).then(value => {
      created = value;
      if (controller.signal.aborted) void cancelGame(value);
      else setGame(value);
    }).catch(e => { if (!controller.signal.aborted) setError(e.message || 'Could not connect to the game server.'); });
    return () => { controller.abort(); if (created) void cancelGame(created); };
  }, [seed, retry]);

  useEffect(() => {
    if (!game) return;
    const controller = new AbortController();
    let timer: number;
    const poll = async () => {
      try {
        const { mafia: privateScript, ...progress } = await fetchSpectator(game, controller.signal);
        if (controller.signal.aborted) return;
        setGame(old => old?.game_id === game.game_id ? { ...old, ...progress } : old);
        setMafia(privateScript); setConnectionError('');
        if (progress.status !== 'running') return;
      } catch (e) {
        if (!controller.signal.aborted) setConnectionError(e instanceof Error ? e.message : 'Reconnecting…');
      }
      if (!controller.signal.aborted) timer = window.setTimeout(poll, 500);
    };
    void poll();
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [game?.game_id]);

  useEffect(() => {
    if (!live || !game) return;
    setShown(timeline.filter(e => e.round_number === round).length);
  }, [timeline, live, round, game?.game_id]);
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 100);
    return () => window.clearInterval(timer);
  }, []);

  const events = timeline.filter(e => e.round_number === round);
  const rounds = [...new Set([1, ...timeline.map(e => e.round_number)])];
  const current = events[Math.min(shown, events.length) - 1];
  const completed = shown >= events.length;
  const name = (id?: string) => game?.cast.find(p => p.agent_id === id)?.name ?? id ?? 'The table';
  const roundFinished = completed && (rounds.some(r => r > round) || game?.status === 'completed');
  const nextRound = () => { setLive(false); setRound(r => r + 1); setShown(1); };
  useEffect(() => { end.current?.scrollIntoView({ block: 'nearest', behavior: 'auto' }); }, [shown, round]);

  const { eliminated, votes, phase: currentPhase } = tableAt(timeline, round, shown);
  const privateView = currentPhase === 'mafia_discussion';
  const activeMafia = mafia?.members.filter(m => !eliminated.has(m.agent_id)) ?? [];
  const discussionStart = events.findIndex(e => e.type === 'DISCUSSION_STARTED');
  const discussionEnd = events.findIndex(e => e.type === 'DISCUSSION_ENDED');
  const duration = events[discussionStart]?.payload.duration_seconds ?? 30;
  const discussionVisible = discussionStart >= 0 && shown > discussionStart;
  const discussionOver = discussionEnd >= 0 && shown > discussionEnd;
  const liveDeadline = events[discussionStart]?.payload.deadline;
  // Replay time follows the event cursor, not a server deadline that may already
  // have expired while the spectator was reading the night conversation.
  const weight = (e: ScriptEvent) => Math.max(1, (e.payload.text?.split(/\s+/).length ?? 0) / 18);
  const discussionEvents = discussionEnd >= 0 ? events.slice(discussionStart, discussionEnd) : [];
  const totalWeight = discussionEvents.reduce((sum, e) => sum + weight(e), 0);
  const elapsedWeight = discussionEvents.slice(0, Math.max(0, shown - 1 - discussionStart)).reduce((sum, e) => sum + weight(e), 0);
  const inDiscussion = discussionVisible && !discussionOver;
  const eventDuration = current ? weight(current) * (inDiscussion && totalWeight > 0 ? duration * 1000 / totalWeight : 6500) : 6500;
  // Buffer the discussion before revealing its first event so its 30-second
  // presentation schedule stays fixed even if the backend is still generating.
  const buffering = !live && discussionEnd < 0 && (inDiscussion || events[shown]?.type === 'DISCUSSION_STARTED');
  useEffect(() => { setEventElapsed(0); }, [current?.event_id, round, game?.game_id, live]);
  useEffect(() => {
    if (live || !current || buffering || completed) return;
    let previous = performance.now();
    const timer = window.setInterval(() => {
      const tick = performance.now();
      const delta = Math.min(tick - previous, 250);
      previous = tick;
      setEventElapsed(value => value + delta * speed);
    }, 50);
    return () => window.clearInterval(timer);
  }, [live, current?.event_id, buffering, completed, speed]);
  useEffect(() => {
    if (!live && !buffering && !completed && eventElapsed >= eventDuration) {
      setEventElapsed(0);
      setShown(n => n + 1);
    }
  }, [live, buffering, completed, eventElapsed, eventDuration]);
  const fraction = Math.min(1, eventElapsed / eventDuration);
  const timed = discussionVisible && !discussionOver && (live ? !!liveDeadline : totalWeight > 0);
  const seconds = discussionOver ? 0 : timed ? live
    ? Math.min(duration, Math.max(0, liveDeadline! - now / 1000))
    : Math.max(0, duration * (1 - (elapsedWeight + (current ? weight(current) : 0) * fraction) / totalWeight))
    : duration;
  const nightEliminated = tableAt(timeline, round, 0).eliminated;
  const nightMafia = mafia?.members.filter(m => !nightEliminated.has(m.agent_id)) ?? [];
  const firstMafia = events.find(e => e.type === 'MAFIA_SPEECH' || e.type === 'MAFIA_TARGET_RESOLVED')?.event_id;

  function entry(e: ScriptEvent) {
    const p = e.payload;
    if (e.type === 'DISCUSSION_STARTED') return <div className="script-phase">Talk it out. You've got 30 seconds, then everyone votes.</div>;
    if (e.type === 'DISCUSSION_ENDED') return <div className="script-phase">Time's up. No more talking — it's time to vote.</div>;
    if (e.type === 'PHASE_CHANGED') {
      const cues: Record<string, string> = { night: 'The town stays asleep. The Mafia makes its choice.', dawn_announcement: 'Everyone, open your eyes. Morning is here.', voting: 'Everyone, cast your vote.', vote_resolution: 'The votes are in.', day_discussion: 'Everyone can speak now.' };
      return <div className="script-phase">{p.phase === 'night' && !firstMafia ? 'The town is asleep. Night actions are underway.' : cues[p.phase ?? ''] ?? phaseNames[p.phase ?? '']}</div>;
    }
    if (e.type === 'AGENT_SPEECH' || e.type === 'MAFIA_SPEECH') return <article className="script-line">
      <span className="script-avatar" aria-hidden="true">{name(p.agent_id).split(' ').map(w => w[0]).slice(0, 2).join('')}</span>
      <div><strong>{name(p.agent_id)}{e.type === 'MAFIA_SPEECH' && <small className="mafia-speaker-tag"> · Mafia only</small>}</strong><p>{p.text}</p></div>
    </article>;
    if (e.type === 'VOTE_CAST') return <p className="script-vote"><strong>{name(p.agent_id)}</strong> votes for <strong>{name(p.target_agent_id)}</strong>.</p>;
    if (e.type === 'PLAYER_ELIMINATED') return <div className="script-verdict"><span>{p.reason === 'night' ? 'Lost during the night' : 'Eliminated by the table'}</span><strong>{name(p.agent_id)}</strong><p>Their role stays hidden.</p></div>;
    if (e.type === 'VOTING_COMPLETED') return <div className="script-tally">{Object.entries(p.tally ?? {}).map(([id, count]) => <span key={id}>{name(id)} <b>{count}</b></span>)}</div>;
    if (e.type === 'MAFIA_TARGET_RESOLVED') return <div className="script-verdict"><span>Mafia only · tonight's target</span><strong>{name(p.target_agent_id)}</strong><p>Mafia, close your eyes. Everyone else, stay asleep until morning.</p></div>;
    if (e.type === 'GAME_ENDED') return <div className="script-ending"><span>THE FINAL WORD</span><h2>{p.winner === 'town' ? 'The town survives.' : 'The Mafia takes control.'}</h2></div>;
    return null;
  }

  return <main className={`script-screen ${privateView ? 'script-private' : ''}`}>
    <header className="script-header"><button className="script-logo" onClick={onBack} aria-label="Return to characters"><img src="/images/mnm-logo.png" alt="MNM"/></button><strong>Round {round}</strong><span className="compact-phase">{phaseNames[currentPhase]}</span><button className="new-game-button" onClick={() => setSeed(s => s + 1)}>New game</button></header>
    {!game ? <section className="script-loading" role={error ? 'alert' : 'status'}><h1>{error ? 'The table is waiting.' : 'Gathering the characters…'}</h1><p>{error || 'Pull up a chair. The game is about to start.'}</p>{error && <><p>Run npm run dev in the frontend folder, then try again.</p><button onClick={() => setRetry(n => n + 1)}>Try again</button></>}</section> : <>
      <div className="script-layout split-layout">
      <div className="split-table-pane"><div className="split-table-heading"><span>{privateView ? 'ONLY THE MAFIA IS AWAKE' : 'THE TABLE'}</span><div className="table-view-controls">
        <div className="speed-control" onBlur={e => { if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setSpeedOpen(false); }} onKeyDown={e => { if (e.key === 'Escape') { setSpeedOpen(false); e.currentTarget.querySelector('button')?.focus(); } }}>
          <button aria-label="Adjust playback speed" title="Adjust playback speed" aria-expanded={speedOpen} aria-controls="playback-speed-popover" onClick={() => setSpeedOpen(v => !v)}><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinejoin="round" aria-hidden="true"><path d="M13 2 4 14h7l-1 8 10-13h-7l1-7Z"/></svg></button>
          {speedOpen && <div id="playback-speed-popover" className="speed-popover"><label htmlFor="playback-speed">Playback speed <output>{speed.toFixed(1)}×</output></label><input id="playback-speed" type="range" min="2" max="4" step="0.1" value={speed} aria-valuetext={`${speed.toFixed(1)} times reading speed`} onChange={e => { setLive(false); setSpeed(Number(e.target.value)); }} /><div><span>2×</span><span>4×</span></div></div>}
        </div>
        <span className="rotation-control"><button aria-label="Rotate camera to speaker" aria-pressed={focus} onClick={() => setFocus(v => !v)}><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true"><path d="M20 8a9 9 0 1 0 1 8M20 3v5h-5"/></svg></button><span role="tooltip">Rotate to each speaker · {focus ? 'on' : 'off'}</span></span>
      </div></div>
      <PlaybackTable cast={game.cast} eliminated={eliminated} votes={votes} phase={currentPhase} current={current} privateView={privateView} mafiaIds={activeMafia.map(m => m.agent_id)} focus={focus}/>
      </div>
      <section className="script-paper" aria-label={`Round ${round} script`}>
        <div className="script-paper-heading"><div><h2>Round {round}</h2></div>
          <div className={`discussion-clock ${timed && seconds <= 5 ? 'is-urgent' : ''} ${timed ? 'is-ticking' : ''}`} role="timer" aria-label={timed ? `${Math.ceil(seconds)} seconds until voting` : '30-second discussion limit'}>
            <svg viewBox="0 0 64 64" aria-hidden="true"><circle cx="32" cy="32" r="27"/><circle className="clock-progress" cx="32" cy="32" r="27" pathLength="100" strokeDasharray="100" strokeDashoffset={100 - seconds / duration * 100}/></svg>
            <b>{Math.ceil(seconds)}<small>s</small></b>
            <span>{discussionOver ? 'VOTING' : timed ? live ? 'UNTIL VOTE' : 'REPLAY TIME' : discussionVisible ? 'BUFFERING' : 'DAY LIMIT'}</span>
          </div>
        </div>
        {(connectionError || game.status === 'failed') && <div className="script-connection-error" role="alert"><p>{connectionError === 'Not Found' ? 'The running backend needs a restart. Stop npm run dev, then run it again.' : connectionError || 'The game stopped unexpectedly.'}</p><button onClick={() => setRetry(n => n + 1)}>Start a new game</button></div>}
        {privateView && <div className="script-private-notice"><strong>Only the Mafia can hear this.</strong><p>{activeMafia.map(m => m.name).join(' and ')} {activeMafia.length === 1 ? 'is' : 'are'} awake. Everyone else has their eyes closed.</p></div>}
        <div className="script-events" aria-label="Select an event to move table playback">
          {buffering && <p role="status">Preparing the discussion for playback…</p>}
          <div className="script-narrator-cue">Everyone, close your eyes. It's night.</div>
          {!events.length && <p>Shhh… the town is falling asleep.</p>}
          {events.slice(0, shown).map((e, i) => <div key={e.event_id} className={`script-event ${e.type.startsWith('MAFIA_') ? 'is-mafia-line' : ''} ${i === shown - 1 ? 'is-current' : ''}`}>
            {e.event_id === firstMafia && i < shown && <div className="script-narrator-cue mafia-cue">Mafia, open your eyes. {nightMafia.length === 1 ? 'Choose your target.' : 'Talk quietly. Who are you going after tonight?'}<small>Only the Mafia is speaking. The town can't hear them.</small></div>}
            <div className="script-event-jump">{entry(e)}</div>{i === shown - 1 && <div ref={end}/>}</div>)}
        </div>
        {roundFinished && rounds.some(r => r > round) && <button className="round-continue" onClick={nextRound}>Round {round} complete · Start Round {round + 1} →</button>}
      </section></div>
      <div className="script-transport split-transport" aria-label="Shared table and transcript playback">
        <button aria-pressed={live} onClick={() => setLive(v => !v)}>Follow live{live ? ' · on' : ''}</button>
        <span>{Math.min(shown, events.length)} / {events.length} events</span>
      </div></>}
  </main>;
}
