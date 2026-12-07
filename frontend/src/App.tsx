import { lazy, Suspense, useState } from 'react';
import WelcomeScreen from './components/WelcomeScreen';
import CharacterLobby from './components/CharacterLobby';
import "./style.css";
const GamePreview = lazy(() => import('./GameScript'));
export default function App() {
  const [screen, setScreen] = useState<'welcome' | 'characters' | 'game'>('welcome');
  const [mafiaChoices, setMafiaChoices] = useState<string[]>([]);
  const navigate = (next: typeof screen) => { setScreen(next); window.scrollTo(0, 0); };
  if (screen === 'welcome') return <WelcomeScreen onStart={() => navigate('characters')} />;
  if (screen === 'characters') return <CharacterLobby onBack={() => navigate('welcome')} onStart={choices => { setMafiaChoices(choices); navigate('game'); }} />;
  return <Suspense fallback={<div className="welcome-loading" role="status">Entering the table…</div>}><GamePreview mafiaChoices={mafiaChoices} onBack={() => navigate('characters')} /></Suspense>;
}
