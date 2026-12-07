import { useState, type CSSProperties } from 'react';
import cast from '../../../backend/data/personalities.json';
import './character-lobby.css';

const traits = {
  talkativeness: ['Talkativeness', 'How often they like to speak.'],
  impulsiveness: ['Impulsiveness', 'How quickly they act on a hunch.'],
  aggressiveness: ['Aggressiveness', 'How directly they challenge others.'],
  analytical: ['Analytical', 'How much they look for evidence.'],
  trust: ['Trust', 'How readily they give others the benefit of the doubt.'],
  confidence: ['Confidence', 'How certain they sound.'],
  loyalty: ['Loyalty', 'How much they stand by their allies.'],
  deceptiveness: ['Deceptiveness', 'How willing they are to bluff.'],
} as const;
type Trait = keyof typeof traits;
const profiles: Record<string, [string, string]> = {
  kevin_hart: ['The entertainer', 'Talks things out, asks big questions, and keeps the room on its toes.'],
  jesse_pinkman: ['The loyal friend', 'Trust matters to him. He follows his gut and stands by his people.'],
  dwayne_johnson: ['The leader', 'Takes charge, backs his allies, and isn’t afraid of a confrontation.'],
  jack_sparrow: ['The trickster', 'Keeps his options open and always has another angle.'],
  tony_stark: ['The challenger', 'Spots holes in an argument and loves to prove a point.'],
  gordon_ramsay: ['The critic', 'Wants straight answers and won’t let a weak story slide.'],
  katniss_everdeen: ['The protector', 'Watches carefully and looks out for the people she trusts.'],
  sofia_vergara: ['The pragmatist', 'Speaks her mind and wants a clear way forward.'],
};

export default function CharacterLobby({ onBack, onStart }: { onBack: () => void; onStart: (mafia: string[]) => void }) {
  const [selected, setSelected] = useState(0);
  const [mafia, setMafia] = useState<string[]>([]);
  const [openTrait, setOpenTrait] = useState<Trait | null>(null);
  const person = cast[selected];
  const colors = ['#eab86a', '#7bc3ae', '#8eacdb', '#b19bea', '#e48c79', '#ee7890', '#a6bf78', '#ce9ed9'];
  return <main className="character-lobby" style={{ '--persona-color': colors[selected] } as CSSProperties}>
    <header className="lobby-header"><button onClick={onBack} aria-label="Back to welcome"><img src="/images/mnm-logo.png" alt="MNM" /></button><span>THE CAST</span></header>
    <div className="lobby-title"><h1>Meet the cast.</h1><span>Explore the characters, then choose two Mafia or let the game pick.</span></div>
    <div className="lobby-layout">
      <section className="persona-grid" aria-label="Explore characters">{cast.map((p, i) => <button key={p.persona_id} className={`persona-card ${selected === i ? 'is-selected' : ''}`} style={{ '--card-color': colors[i] } as CSSProperties} aria-pressed={selected === i} aria-controls="persona-details" onClick={() => { setSelected(i); setOpenTrait(null); }}>
        
        <span className="persona-monogram" aria-hidden="true">{p.display_name.split(' ').map(n => n[0]).join('')}</span>
        <strong>{p.display_name}</strong><span className="card-archetype">{mafia.includes(p.persona_id) ? 'Mafia selected' : profiles[p.persona_id]?.[0]}</span>
      </button>)}</section>
      <section id="persona-details" className="persona-details" aria-label={`${person.display_name} persona`}>
        <p className="detail-eyebrow">CHARACTER DETAILS</p><h2>{person.display_name}</h2><p className="detail-archetype">{profiles[person.persona_id]?.[0]}</p>
        <p className="persona-summary">{profiles[person.persona_id]?.[1]}</p>
        <div className="mafia-selection"><div><strong>Choose your Mafia</strong><span>{mafia.length === 0 ? 'Random selection' : `${mafia.length} of 2 selected`}</span></div><button type="button" aria-pressed={mafia.includes(person.persona_id)} disabled={!mafia.includes(person.persona_id) && mafia.length === 2} onClick={() => setMafia(current => current.includes(person.persona_id) ? current.filter(id => id !== person.persona_id) : [...current, person.persona_id])}>{mafia.includes(person.persona_id) ? 'Remove from Mafia' : 'Choose as Mafia'}</button>{mafia.length > 0 && <button type="button" className="mafia-random" onClick={() => setMafia([])}>Choose randomly</button>}</div>
        <div className="trait-heading"><h3>Traits</h3><span>Out of 100</span></div>
        <div className="persona-traits">{(Object.keys(traits) as Trait[]).map(key => <div className="trait-row" key={key}>
          <div className="trait-label"><span className="trait-help"><button aria-expanded={openTrait === key} aria-describedby={`trait-${key}`} onClick={() => setOpenTrait(openTrait === key ? null : key)} onKeyDown={e => { if (e.key === 'Escape') setOpenTrait(null); }}>{traits[key][0]}</button><span id={`trait-${key}`} role="tooltip" className={`trait-tooltip ${openTrait === key ? 'is-open' : ''}`}>{traits[key][1]}</span></span><b>{Math.round(person.personality[key] * 100)}</b></div>
          <meter min="0" max="100" value={person.personality[key] * 100} aria-label={traits[key][0]} />
        </div>)}</div>
        <p className="lobby-note">Traits describe the game persona. Roles are assigned at the start.</p>
      </section>
    </div>
    <footer className="lobby-footer"><div><strong>Ready to play?</strong><span>{mafia.length === 1 ? 'Choose one more Mafia character, or choose randomly.' : mafia.length === 2 ? `Mafia: ${mafia.map(id => cast.find(p => p.persona_id === id)?.display_name).join(' and ')}` : 'All eight characters join. Mafia will be chosen randomly.'}</span></div><button className="lobby-start" disabled={mafia.length === 1} onClick={() => onStart(mafia)}>Start Game</button></footer>
  </main>;
}
