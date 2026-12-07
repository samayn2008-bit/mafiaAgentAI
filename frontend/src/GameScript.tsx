import { useEffect, useMemo, useRef, useState } from 'react';
import PlaybackTable from './components/scene/PlaybackTable';
import { spectatorTimeline, tableAt } from './services/playback';
import { createGame, fetchSpectator, cancelGame, type GameScript as Script, type MafiaScript, type ScriptEvent } from './services/api';
import './script.css';
import { useMaze } from './components/useMaze';
const phaseNames: Record<string, string> = { mafia_discussion: 'Only the Mafia is awake', night: 'Night falls', dawn_announcement: 'Dawn', day_discussion: 'The discussion', voting: 'The vote', vote_resolution: 'The verdict', game_ended: 'Game over' };
const newSeed = () => crypto.getRandomValues(new Uint32Array(1))[0] & 0x7fffffff;

export default function GameScript({ onBack, mafiaChoices }: { onBack: () => void; mafiaChoices: string[] }) {
  const rootRef = useRef<HTMLElement>(null);
  useMaze(rootRef);
  const [live, setLive] = useState(false);
  const [now, setNow] = useState(Date.now());
  const [connectionError, setConnectionError] = useState('');
  const [seed, setSeed] = useState(newSeed);
  const [game, setGame] = useState<Script | null>(null);
  const [error, setError] = useState('');
  const [retry, setRetry] = useState(0);
  const [round, setRound] = useState(1);
  const [shown, setShown] = useState(1);
  const [voiceEnabled, setVoiceEnabled] = useState(true);
  const [voiceError, setVoiceError] = useState('');
  const audioCache = useRef(new Map<number, Promise<string>>());
  const audioUrls = useRef(new Set<string>());
  const audioPlayer = useRef<HTMLAudioElement | null>(null);
  const playedEvent = useRef<string>('');
  const [eventElapsed, setEventElapsed] = useState(0);

  const [mafia, setMafia] = useState<MafiaScript | null>(null);
  const [focus, setFocus] = useState(true);
  const eventsPane = useRef<HTMLDivElement>(null);
  const timeline = useMemo(() => spectatorTimeline(game?.events ?? [], mafia?.events ?? []), [game?.events, mafia?.events]);

  useEffect(() => () => {
    audioPlayer.current?.pause();
    for (const url of audioUrls.current) URL.revokeObjectURL(url);
    audioUrls.current.clear();
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    setGame(null); setError(''); setMafia(null); setVoiceEnabled(true); setVoiceError('');
    audioPlayer.current?.pause(); audioCache.current.clear(); playedEvent.current = '';
    for (const url of audioUrls.current) URL.revokeObjectURL(url); audioUrls.current.clear();
    setRound(1); setShown(1); setLive(false); setConnectionError('');
    let created: Script | null = null;
    createGame(seed, new AbortController().signal, mafiaChoices).then(value => {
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
  // Keep automatic transcript scrolling inside its own pane. scrollIntoView()
  // can also scroll page ancestors, making the timer and voting header appear
  // to drift over the transcript.
  useEffect(() => {
    const pane = eventsPane.current;
    if (pane) pane.scrollTop = pane.scrollHeight;
  }, [shown, round]);

  const { eliminated, votes, phase: currentPhase } = tableAt(timeline, round, shown);
  const privateView = currentPhase === 'mafia_discussion';
  const activeMafia = mafia?.members.filter(m => !eliminated.has(m.agent_id)) ?? [];
  const discussionStart = events.findIndex(e => e.type === 'DISCUSSION_STARTED');
  const discussionEnd = events.findIndex(e => e.type === 'DISCUSSION_ENDED');
  const duration = events[discussionStart]?.payload.duration_seconds ?? 40;
  const discussionVisible = discussionStart >= 0 && shown > discussionStart;
  const discussionOver = discussionEnd >= 0 && shown > discussionEnd;
  const liveDeadline = events[discussionStart]?.payload.deadline;
  // Replay time follows the event cursor, not a server deadline that may already
  // have expired while the spectator was reading the night conversation.
  const weight = (e: ScriptEvent) => Math.max(1, (e.payload.text?.split(/\s+/).length ?? 0) / 18);
  const discussionEvents = discussionStart >= 0 ? events.slice(discussionStart, discussionEnd >= 0 ? discussionEnd : undefined) : [];
  const totalWeight = discussionEvents.reduce((sum, e) => sum + weight(e), 0);
  const elapsedWeight = discussionEvents.slice(0, Math.max(0, shown - 1 - discussionStart)).reduce((sum, e) => sum + weight(e), 0);
  const inDiscussion = discussionVisible && !discussionOver;
  const eventDuration = current ? Math.max(2000, weight(current) * 4000) : 2000;
  // Play available lines immediately; the rest of the discussion can arrive
  // while the viewer listens instead of holding the entire round until it ends.
  const buffering = false;
  const voiced = (e: ScriptEvent) => ['GAME_STARTED', 'AGENT_SPEECH', 'MAFIA_SPEECH', 'DOCTOR_PROTECTED', 'INVESTIGATION_RESULT', 'DISCUSSION_STARTED', 'DISCUSSION_ENDED', 'PHASE_CHANGED', 'PLAYER_ELIMINATED', 'MAFIA_TARGET_RESOLVED', 'NIGHT_SURVIVED', 'VOTE_CAST', 'GAME_ENDED'].includes(e.type);
  useEffect(() => {
    if (!voiceEnabled || !game || live) return;
    // Generate only a small window ahead to limit cost and avoid consuming a whole game at once.
    for (const event of events.slice(Math.max(0, shown - 1), shown + 4)) {
      if (!voiced(event) || audioCache.current.has(event.event_id)) continue;
      const promise = fetch(`/api/games/${game.game_id}/audio/${event.event_id}`, {
        method: 'POST', headers: { Authorization: `Bearer ${game.spectator_token}` }
      }).then(async response => {
        if (!response.ok) { const data = await response.json().catch(() => ({})); throw new Error(data.detail || 'Voice generation failed.'); }
        const url = URL.createObjectURL(await response.blob());
        audioUrls.current.add(url); return url;
      });
      // Attach a handler even for prefetches, which may fail before playback reaches them.
      promise.catch(() => { if (audioCache.current.get(event.event_id) === promise) audioCache.current.delete(event.event_id); });
      audioCache.current.set(event.event_id, promise);
    }
  }, [voiceEnabled, game?.game_id, timeline, round, shown, live]);
  useEffect(() => { setEventElapsed(0); }, [current?.event_id, round, game?.game_id, live]);
  useEffect(() => {
    if (live || !current || buffering) return;
    if (voiceEnabled && voiced(current)) {
      const eventKey = `${game?.game_id}:${current.event_id}`;
      if (playedEvent.current === eventKey) return;
      let cancelled = false;
      const promise = audioCache.current.get(current.event_id);
      if (!promise) return;
      promise.then(url => {
        if (cancelled) return;
        const audio = new Audio(url); audioPlayer.current = audio;
        audio.ontimeupdate = () => setEventElapsed(audio.duration ? audio.currentTime / audio.duration * eventDuration : 0);
        audio.onended = () => { if (!cancelled) { playedEvent.current = eventKey; setShown(n => n + 1); } };
        audio.onerror = () => { if (!cancelled) { setVoiceEnabled(false); setVoiceError('Audio playback failed. Continuing with text.'); } };
        audio.play().catch(() => { if (!cancelled) { setVoiceEnabled(false); setVoiceError('Audio playback was blocked. Enable voices to try again.'); } });
      }).catch((error: Error) => { if (!cancelled) { setVoiceEnabled(false); setVoiceError(error.message); } });
      return () => { cancelled = true; audioPlayer.current?.pause(); audioPlayer.current = null; };
    }
  }, [live, current?.event_id, buffering, voiceEnabled, game?.game_id]);
  useEffect(() => {
    if (live || !current || buffering || completed || (voiceEnabled && voiced(current))) return;
    let previous = performance.now();
    const timer = window.setInterval(() => {
      const tick = performance.now(); const delta = Math.min(tick - previous, 250); previous = tick;
      setEventElapsed(value => value + delta);
    }, 50);
    return () => window.clearInterval(timer);
  }, [live, current?.event_id, buffering, completed, voiceEnabled, game?.game_id]);
  useEffect(() => {
    if (!live && !buffering && !completed && !(voiceEnabled && current && voiced(current)) && eventElapsed >= eventDuration) {
      setEventElapsed(0); setShown(n => n + 1);
    }
  }, [live, buffering, completed, eventElapsed, eventDuration, voiceEnabled, current?.event_id]);
  const fraction = Math.min(1, eventElapsed / eventDuration);
  const timed = discussionVisible && !discussionOver && (live ? !!liveDeadline : totalWeight > 0);
  const seconds = discussionOver ? 0 : timed ? live
    ? Math.min(duration, Math.max(0, liveDeadline! - now / 1000))
    : Math.max(discussionEnd < 0 ? 1 : 0, duration * (1 - (elapsedWeight + (current ? weight(current) : 0) * fraction) / Math.max(totalWeight, 7)))
    : duration;
  const nightEliminated = tableAt(timeline, round, 0).eliminated;
  const nightMafia = mafia?.members.filter(m => !nightEliminated.has(m.agent_id)) ?? [];
  const firstMafia = events.find(e => e.type === 'MAFIA_SPEECH' || e.type === 'MAFIA_TARGET_RESOLVED')?.event_id;

  function entry(e: ScriptEvent) {
    const p = e.payload;
    if (e.type === 'GAME_STARTED') return <div className="script-narrator-cue">Shhh... everyone is sleeping.</div>;
    if (e.type === 'DOCTOR_PROTECTED' || e.type === 'INVESTIGATION_RESULT') return <article className={`script-role-choice ${e.type === 'DOCTOR_PROTECTED' ? 'doctor-choice' : 'police-choice'}`}>
      <div className="script-phase">{e.type === 'DOCTOR_PROTECTED' ? 'Doctor, open your eyes. Choose someone to protect.' : 'Police, open your eyes. Choose someone to investigate.'}</div>
      <strong>{name(p.agent_id)} · {e.type === 'DOCTOR_PROTECTED' ? 'Doctor' : 'Police'}</strong>
      <p>{e.type === 'DOCTOR_PROTECTED' ? 'Protects' : 'Investigates'} {name(p.target_agent_id)}.</p><p><em>{p.reason}</em></p>
      {e.type === 'INVESTIGATION_RESULT' && <p>Private result: {p.is_mafia ? 'Mafia' : 'Not Mafia'}.</p>}
      <small>Private night action · close your eyes again.</small>
    </article>;
    if (e.type === 'NIGHT_SURVIVED') return <div className="script-phase">Morning is here. Nobody was lost during the night.</div>;
    if (e.type === 'DISCUSSION_STARTED') return <div className="script-phase">Talk it out. You've got {p.duration_seconds ?? 40} seconds, then everyone votes.</div>;
    if (e.type === 'DISCUSSION_ENDED') return <div className="script-phase">Time's up. No more talking — it's time to vote.</div>;
    if (e.type === 'PHASE_CHANGED') {
      const cues: Record<string, string> = { night: 'The town stays asleep. The Mafia makes its choice.', dawn_announcement: 'Everyone, open your eyes. Morning is here.', voting: 'Everyone, cast your vote.', vote_resolution: 'The votes are in.', day_discussion: 'Everyone can speak now.' };
      return <div className="script-phase">{p.phase === 'night' && !firstMafia ? 'The town is asleep. Night actions are underway.' : cues[p.phase ?? ''] ?? phaseNames[p.phase ?? '']}</div>;
    }
    if (e.type === 'AGENT_SPEECH' || e.type === 'MAFIA_SPEECH') return <article className="script-line">
      <span className="script-avatar" aria-hidden="true">{name(p.agent_id).split(' ').map(w => w[0]).slice(0, 2).join('')}</span>
      <div><strong>{name(p.agent_id)}{e.type === 'MAFIA_SPEECH' && <small className="mafia-speaker-tag"> · Mafia only</small>}</strong><p>{p.text}</p></div>
    </article>;
    if (e.type === 'VOTE_CAST') {
      const reason = mafia?.events.find(x => x.type === 'VOTE_REASON' && x.round_number === e.round_number && x.payload.agent_id === p.agent_id && x.event_id < e.event_id)?.payload.reason;
      return <p className="script-vote"><strong>{name(p.agent_id)}</strong> votes for <strong>{name(p.target_agent_id)}</strong>.
        {reason && <span className="vote-info"><button type="button" aria-label={`Why ${name(p.agent_id)} voted for ${name(p.target_agent_id)}`} aria-describedby={`vote-reason-${e.event_id}`}>i</button><span role="tooltip" id={`vote-reason-${e.event_id}`}>{reason}</span></span>}</p>;
    }
    if (e.type === 'PLAYER_ELIMINATED') {
      const role = ({ mafia: 'Mafia', citizen: 'a Citizen', detective: 'the Police Officer', doctor: 'the Doctor' } as Record<string, string>)[p.role ?? ''];
      return <div className="script-verdict"><span>{p.reason === 'night' ? 'Lost during the night' : 'Eliminated by the table'}</span><strong>{name(p.agent_id)}</strong><p>{role ? `They were ${role}.` : 'Their role stays hidden.'}</p></div>;
    }
    if (e.type === 'VOTING_COMPLETED') return <div className="script-tally">{Object.entries(p.tally ?? {}).map(([id, count]) => <span key={id}>{name(id)} <b>{count}</b></span>)}</div>;
    if (e.type === 'MAFIA_TARGET_RESOLVED') return <div className="script-verdict"><span>Mafia only · tonight's target</span><strong>{name(p.target_agent_id)}</strong><p>Mafia, close your eyes. Everyone else, stay asleep until morning.</p></div>;
    if (e.type === 'GAME_ENDED') return <div className="script-ending"><span>THE FINAL WORD</span><h2>{p.winner === 'town' ? 'The town survives.' : 'The Mafia takes control.'}</h2></div>;
    return null;
  }

  return <main ref={rootRef} className={`script-screen ${privateView ? 'script-private' : ''}`}>
    <div className="game-maze" aria-hidden="true"><div className="maze-blue"/><div className="maze-horizontal"/><div className="maze-red"/></div>
    <header className="script-header"><button className="script-logo" onClick={onBack} aria-label="Return to characters"><img src="/images/mnm-logo.png" alt="MNM"/></button><strong>Round {round}</strong><span className="compact-phase">{phaseNames[currentPhase]}</span><button className="new-game-button" onClick={() => setSeed(newSeed())}>New game</button></header>
    {!game ? <section className="script-loading" role={error ? 'alert' : 'status'}><h1>{error ? 'The table is waiting.' : 'Gathering the characters…'}</h1><p>{error || 'Pull up a chair. The game is about to start.'}</p>{error && <><p>Run npm run dev in the frontend folder, then try again.</p><button onClick={() => setRetry(n => n + 1)}>Try again</button></>}</section> : <>
      <div className="script-layout split-layout">
      <div className="split-table-pane"><div className="split-table-heading"><span>{privateView ? 'ONLY THE MAFIA IS AWAKE' : 'THE TABLE'}</span><div className="table-view-controls">
        <button onClick={() => { setLive(false); setVoiceError(''); setVoiceEnabled(v => !v); }} aria-pressed={voiceEnabled}>{voiceEnabled ? 'Voices on' : 'Enable voices'}</button>
        <span className="rotation-control"><button aria-label="Rotate camera to speaker" aria-pressed={focus} onClick={() => setFocus(v => !v)}><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true"><path d="M20 8a9 9 0 1 0 1 8M20 3v5h-5"/></svg></button><span role="tooltip">Rotate to each speaker · {focus ? 'on' : 'off'}</span></span>
      </div></div>
      <PlaybackTable cast={game.cast} eliminated={eliminated} votes={votes} phase={currentPhase} current={current} privateView={privateView} mafiaIds={activeMafia.map(m => m.agent_id)} focus={focus}/>
      </div>
      <section className="script-paper" aria-label={`Round ${round} script`}>
        <div className="script-paper-heading"><div><h2>Round {round}</h2></div>
          <div className={`discussion-clock ${timed && seconds <= 5 ? 'is-urgent' : ''} ${timed ? 'is-ticking' : ''}`} role="timer" aria-label={timed ? `${Math.ceil(seconds)} seconds until voting` : `${duration}-second discussion limit`}>
            <svg viewBox="0 0 64 64" aria-hidden="true"><circle cx="32" cy="32" r="27"/><circle className="clock-progress" cx="32" cy="32" r="27" pathLength="100" strokeDasharray="100" strokeDashoffset={100 - seconds / duration * 100}/></svg>
            <b>{`${Math.floor(Math.ceil(seconds) / 60)}:${String(Math.ceil(seconds) % 60).padStart(2, '0')}`}</b>
            <span>{discussionOver ? 'VOTING' : timed ? live ? 'UNTIL VOTE' : 'REPLAY TIME' : discussionVisible ? 'BUFFERING' : 'DAY LIMIT'}</span>
          </div>
        </div>
        {(connectionError || game.status === 'failed') && <div className="script-connection-error" role="alert"><p>{connectionError === 'Not Found' ? 'The running backend needs a restart. Stop npm run dev, then run it again.' : connectionError || 'The game stopped unexpectedly.'}</p><button onClick={() => setRetry(n => n + 1)}>Start a new game</button></div>}
        {privateView && <div className="script-private-notice"><strong>Only the Mafia can hear this.</strong><p>{activeMafia.map(m => m.name).join(' and ')} {activeMafia.length === 1 ? 'is' : 'are'} awake. Everyone else has their eyes closed.</p></div>}
        <div ref={eventsPane} className="script-events" aria-label="Select an event to move table playback">
          {buffering && <p role="status">Preparing the discussion for playback…</p>}
          {!events.length && <p>Shhh… the town is falling asleep.</p>}
          {events.slice(0, shown).map((e, i) => <div key={e.event_id} className={`script-event ${e.type.startsWith('MAFIA_') ? 'is-mafia-line' : ''} ${i === shown - 1 ? 'is-current' : ''}`}>
            {e.event_id === firstMafia && i < shown && <div className="script-narrator-cue mafia-cue">Mafia, open your eyes. {nightMafia.length === 1 ? 'Choose your target.' : 'Talk quietly. Who are you going after tonight?'}<small>Only the Mafia is speaking. The town can't hear them.</small></div>}
            <div className="script-event-jump">{entry(e)}</div></div>)}
        </div>
        {roundFinished && rounds.some(r => r > round) && <button className="round-continue" onClick={nextRound}>Round {round} complete · Start Round {round + 1} →</button>}
      </section></div>
      <div className="script-transport split-transport" aria-label="Shared table and transcript playback">
        
        {voiceError && <span role="alert">{voiceError}</span>}
        <span role="status">{game.mode === 'model' ? `AI dialogue${game.model_fallbacks ? ` · ${game.model_fallbacks} fallback ${game.model_fallbacks === 1 ? 'line' : 'lines'}` : ''}` : 'Offline dialogue'}</span>
        <span>{Math.min(shown, events.length)} / {events.length} events</span>
      </div></>}
  </main>;
}
