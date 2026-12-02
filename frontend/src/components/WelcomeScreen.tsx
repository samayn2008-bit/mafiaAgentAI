import { useEffect, useRef } from 'react';

export default function WelcomeScreen({ onStart }: { onStart: () => void }) {
  const rootRef = useRef<HTMLElement>(null);

  useEffect(() => {
    const root = rootRef.current;
    if (!root) return;
    const tileHeight = 320;
    const makeMaze = (color: string, horizontal = false) => {
      // A compact SVG tile: irregular connected paths, generated once and
      // repeated by CSS. The browser only animates background-position.
      let seed = 281904;
      const random = () => ((seed = (seed * 1664525 + 1013904223) >>> 0) / 4294967296);
      const paths: string[] = [];
      const cols = 32, rows = 16, cell = 24;
      const seen = new Set<string>(['0,0']);
      const stack: [number, number][] = [[0, 0]];
      while (stack.length) {
        const [x, y] = stack[stack.length - 1];
        const options = [[0,-1],[1,0],[0,1],[-1,0]].map(([dx,dy]) => [x+dx,(y+dy+rows)%rows] as [number,number]).filter(([nx,ny]) => nx>=0 && nx<cols && !seen.has(`${nx},${ny}`));
        if (!options.length) { stack.pop(); continue; }
        const [nx,ny] = options[Math.floor(random()*options.length)]; seen.add(`${nx},${ny}`); stack.push([nx,ny]);
        const x1=x*cell+12,y1=y*cell+12,x2=nx*cell+12,y2=ny*cell+12;
        paths.push(`M${x1} ${y1} L${x2} ${y2}`);
      }
      for(let i=0;i<95;i++) { const x=Math.floor(random()*cols)*cell+12,y=Math.floor(random()*rows)*cell+12,dir=random()<.5?1:-1; paths.push(`M${x} ${y} h${dir*24} v${(random()<.5?1:-1)*12}`); }
      const svg=`<svg xmlns="http://www.w3.org/2000/svg" width="${horizontal?tileHeight:768}" height="${horizontal?768:tileHeight}" viewBox="${horizontal?`0 0 ${tileHeight} 768`:`0 0 768 ${tileHeight}`}" ><rect width="100%" height="100%" fill="#071521"/><defs><filter id="glow" x="-60%" y="-60%" width="220%" height="220%"><feGaussianBlur stdDeviation="7" result="blur"/><feMerge><feMergeNode in="blur"/><feMergeNode in="SourceGraphic"/></feMerge></filter></defs><g transform="${horizontal?`translate(0 768) rotate(-90)`:``}"><path d="${paths.join(' ')}" fill="none" stroke="${color}" stroke-width="5.5" opacity=".42" filter="url(#glow)"/><path d="${paths.join(' ')}" fill="none" stroke="${color}" stroke-width="1.8" opacity="1" filter="url(#glow)" stroke-linecap="round" stroke-linejoin="round"/></g></svg>`;
      return `url("data:image/svg+xml,${encodeURIComponent(svg)}")`;
    };
    root.style.setProperty('--maze-blue', makeMaze('#32cfff'));
    root.style.setProperty('--maze-red', makeMaze('#ff123d'));
    root.style.setProperty('--maze-sideways', makeMaze('#4fd3ff', true));
    root.style.setProperty('--maze-tile-height', `${tileHeight}px`);
    const move = (event: PointerEvent) => {
      const rect = root.getBoundingClientRect();
      root.style.setProperty('--cursor-x', `${event.clientX - rect.left}px`);
      root.style.setProperty('--cursor-y', `${event.clientY - rect.top}px`);
    };
    root.addEventListener('pointermove', move);
    return () => root.removeEventListener('pointermove', move);
  }, []);

  return <main ref={rootRef} className="welcome">
    <div className="maze-blue" aria-hidden="true"/><div className="maze-horizontal" aria-hidden="true"/><div className="maze-red" aria-hidden="true"/>
    <div className="welcome-shade" aria-hidden="true" />
    <header className="welcome-header"><span className="welcome-wordmark">AI MAFIA</span><span className="welcome-edition">A MULTI-AGENT EXPERIMENT</span></header>
    <section className="welcome-title"><p>FIVE MINDS. ONE SYSTEM.</p><h1>AI MAFIA</h1><span>Enter the maze. Trust no one.</span></section>
    <section className="welcome-action"><p className="welcome-invitation">FOLLOW THE SIGNAL</p><button className="start-game" onClick={onStart}>START GAME <span aria-hidden="true">⟶</span></button><p className="welcome-disclosure">Move your cursor to shift the light</p></section>
    <footer className="welcome-footer"><span>IEEE ML / AI CLUB</span><span>TRUST IS A HUMAN WEAKNESS.</span></footer>
  </main>;
}
