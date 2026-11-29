import { useState } from 'react';
import MafiaScene, { players } from './components/scene/MafiaScene';
import './style.css';
export default function GamePreview({ onBack }: { onBack: () => void }) {
  const [speaker] = useState(0);
  return <main className="round-screen">
    <div className="hall-glow" aria-hidden="true" />
    <button className="mnm-home" onClick={onBack} aria-label="Return to welcome screen"><img className="mnm-logo" src="/images/mnm-logo.png" alt="MNM" /></button>
    <div className="round-title"><span>THE COUNCIL CHAMBER</span><h1>The Round Table</h1></div>
    <div className="round-table-scene"><MafiaScene speaker={speaker} night={false} voting={false} focus={false}/></div>
    <div className="round-seats" aria-label="Eight players seated at the table">{players.map((p,i)=><div className="round-seat" key={p.name} style={{'--seat-color':p.color} as React.CSSProperties}><span className="seat-gem">{String(i+1).padStart(2,'0')}</span><span>{p.name}</span></div>)}</div>
    <div className="round-caption"><span className="caption-rule"/><p>{players[speaker].name} <span>is considering their next move</span></p><span className="caption-rule"/></div>
  </main>;
}
