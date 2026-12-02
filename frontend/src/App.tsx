import { lazy, Suspense, useState } from 'react';
import WelcomeScreen from './components/WelcomeScreen';
import "./style.css";
const GamePreview = lazy(() => import('./GamePreview'));
export default function App() {
  const [started, setStarted] = useState(false);
  if (!started) return <WelcomeScreen onStart={() => { setStarted(true); window.scrollTo(0, 0); }} />;
  return <Suspense fallback={<div className="welcome-loading" role="status">Entering the table…</div>}><GamePreview onBack={() => { setStarted(false); window.scrollTo(0, 0); }} /></Suspense>;
}
