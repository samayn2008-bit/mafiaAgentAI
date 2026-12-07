import { useRef } from 'react';
import { useMaze } from './useMaze';

export default function WelcomeScreen({ onStart }: { onStart: () => void }) {
  const rootRef = useRef<HTMLElement>(null);

  useMaze(rootRef);

  return <main ref={rootRef} className="welcome">
    <div className="maze-blue" aria-hidden="true"/><div className="maze-horizontal" aria-hidden="true"/><div className="maze-red" aria-hidden="true"/>
    <div className="welcome-shade" aria-hidden="true" />
    <header className="welcome-header"><span className="welcome-wordmark">AI MAFIA</span><span className="welcome-edition">A MULTI-AGENT EXPERIMENT</span></header>
    <section className="welcome-title"><p>EIGHT MINDS. ONE SYSTEM.</p><h1>THE LAST TABLE</h1><span>Enter the maze. Trust no one.</span></section>
    <section className="welcome-action"><button className="start-game" onClick={onStart}>START GAME <span aria-hidden="true">⟶</span></button></section>
    <footer className="welcome-footer"><span>IEEE ML / AI CLUB</span><span>TRUST IS A HUMAN WEAKNESS.</span></footer>
  </main>;
}
