import { useState, type CSSProperties } from 'react';
import cast from '../../../backend/data/personalities.json';
import './character-lobby.css';

const traits = {
  talkativeness: ['Talkativeness', 'How much they speak. Higher scores favor longer contributions and more requests for the floor.'],
  impulsiveness: ['Impulsiveness', 'How quickly they act on a hunch. Higher scores lower the threshold for accusations and make votes less predictable.'],
  aggressiveness: ['Aggressiveness', 'How strongly they confront others. Higher scores favor forceful accusations and counterattacks.'],
  analytical: ['Analytical', 'How much they rely on evidence. Higher scores favor checking statements, votes and contradictions.'],
  trust: ['Trust', 'How readily they believe others. Lower scores start from greater suspicion; higher scores give people more benefit of the doubt.'],
  confidence: ['Confidence', 'How certain they sound. Higher scores make claims more assertive, even when the character is guessing.'],
  loyalty: ['Loyalty', 'How much relationships matter. Higher scores favor defending allies and considering teammates’ suggestions.'],
  deceptiveness: ['Deceptiveness', 'How willing they are to bluff. Higher scores favor misleading claims and strategic voting when their role calls for it.'],
} as const;
type Trait = keyof typeof traits;
const profiles: Record<string, [string, string]> = {
  kevin_hart: ['The room mover', 'Wants to be heard and keep the room on his side. Expect confident questions, big reactions and an effort to talk through the tension.'],
  jesse_pinkman: ['The loyal wildcard', 'Leans on personal bonds when the table gets tense. He may act on instinct, but turning against someone he trusts comes at a cost.'],
  dwayne_johnson: ['The commanding ally', 'Tries to take charge and stand behind his allies. Confidence and confrontation make him hard to ignore when accusations start flying.'],
  jack_sparrow: ['The slippery strategist', 'Looks for an escape route and a useful angle. Suspicious, analytical and comfortable bluffing, he can make a convincing case while keeping his options open.'],
  tony_stark: ['The sharp challenger', 'Wants the argument to make sense—and wants to win it. He presses contradictions and pushes back hard when someone challenges him.'],
  gordon_ramsay: ['The relentless critic', 'Demands a reason behind every claim. Low trust and high aggression make weak explanations an invitation to push harder.'],
  katniss_everdeen: ['The guarded protector', 'Protects the people she trusts and watches everyone else closely. She speaks less, but loyalty and instinct can make her interventions decisive.'],
  sofia_vergara: ['The confident pragmatist', 'Wants a clear answer and a practical way forward. She is assertive without leaning heavily on deception, balancing instinct with a fair hearing.'],
};

export default function CharacterLobby({ onBack, onStart }: { onBack: () => void; onStart: () => void }) {
  const [selected, setSelected] = useState(0);
  const [openTrait, setOpenTrait] = useState<Trait | null>(null);
  const person = cast[selected];
  const colors = ['#eab86a', '#7bc3ae', '#8eacdb', '#b19bea', '#e48c79', '#ee7890', '#a6bf78', '#ce9ed9'];
  return <main className="character-lobby" style={{ '--persona-color': colors[selected] } as CSSProperties}>
    <header className="lobby-header"><button onClick={onBack} aria-label="Back to welcome"><img src="/images/mnm-logo.png" alt="MNM" /></button><span>THE CAST / 08</span></header>
    <div className="lobby-title"><p>BEFORE THE FIRST ACCUSATION</p><h1>Know who you're sitting with.</h1><span>Eight personalities. Eight ways to play. Select a card to get to know them.</span></div>
    <div className="lobby-layout">
      <section className="persona-grid" aria-label="Explore characters">{cast.map((p, i) => <button key={p.persona_id} className={`persona-card ${selected === i ? 'is-selected' : ''}`} style={{ '--card-color': colors[i] } as CSSProperties} aria-pressed={selected === i} aria-controls="persona-details" onClick={() => { setSelected(i); setOpenTrait(null); }}>
        <span className="card-number">{String(i + 1).padStart(2, '0')}<span>{selected === i ? '●' : '↗'}</span></span>
        <span className="persona-monogram" aria-hidden="true">{p.display_name.split(' ').map(n => n[0]).join('')}</span>
        <span className="card-archetype">{profiles[p.persona_id]?.[0]}</span><strong>{p.display_name}</strong><span className="card-hint">{selected === i ? 'Exploring character' : 'Explore persona'}</span>
      </button>)}</section>
      <section id="persona-details" className="persona-details" aria-label={`${person.display_name} persona`}>
        <p className="detail-eyebrow">CHARACTER DOSSIER / {String(selected + 1).padStart(2, '0')}</p><h2>{person.display_name}</h2><p className="detail-archetype">{profiles[person.persona_id]?.[0]}</p>
        <h3>What drives them</h3><p>{profiles[person.persona_id]?.[1]}</p>
        <h3>At the table</h3><p>{person.speech_style}</p>
        <div className="trait-heading"><h3>Personality traits</h3><span>Score / 100</span></div>
        <div className="persona-traits">{(Object.keys(traits) as Trait[]).map(key => <div className="trait-row" key={key}>
          <div className="trait-label"><span className="trait-help"><button aria-expanded={openTrait === key} aria-describedby={`trait-${key}`} onClick={() => setOpenTrait(openTrait === key ? null : key)} onKeyDown={e => { if (e.key === 'Escape') setOpenTrait(null); }}>{traits[key][0]} <span aria-hidden="true">↗</span></button><span id={`trait-${key}`} role="tooltip" className={`trait-tooltip ${openTrait === key ? 'is-open' : ''}`}>{traits[key][1]}</span></span><b>{Math.round(person.personality[key] * 100)}</b></div>
          <meter min="0" max="100" value={person.personality[key] * 100} aria-label={traits[key][0]} />
        </div>)}</div>
        <p className="lobby-note">These are game-persona scores, not assessments of the real people. Roles are assigned when the game starts.</p>
      </section>
    </div>
    <footer className="lobby-footer"><div><strong>Everyone has a seat.</strong><span>Explore any character. All eight will play.</span></div><button className="lobby-start" onClick={onStart}>Start Game <span aria-hidden="true">↗</span></button></footer>
  </main>;
}
