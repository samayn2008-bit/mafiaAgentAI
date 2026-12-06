import { Component, ReactNode, Suspense, useRef } from 'react';
import { Canvas, useFrame } from '@react-three/fiber';
import { Vector3 } from 'three';
import MafiaTable from './MafiaTable';
import Character3D from './Character3D';
export const players = [
  {name:'Atlas',color:'#718fa9',trait:'The strategist'}, {name:'Cleo',color:'#bc8a68',trait:'The skeptic'},
  {name:'Felix',color:'#8a9a75',trait:'The wildcard'}, {name:'Iris',color:'#9e7a9f',trait:'The observer'},
  {name:'Juno',color:'#c4a45e',trait:'The diplomat'}, {name:'Knox',color:'#ae716b',trait:'The challenger'},
  {name:'Nova',color:'#6a9a99',trait:'The analyst'}, {name:'Otto',color:'#8b89ac',trait:'The storyteller'},
];
function Camera({ speaker, focus, count }: {speaker:number; focus:boolean;count:number}) {
  const target = useRef(new Vector3(0, .5, 0));
  const orbit = useRef(Math.atan2(8, 10));
  const lastSpeaker = useRef(-1);
  const desired = useRef(new Vector3());
  const lookAt = useRef(new Vector3());
  useFrame(({camera},delta) => {
    if (speaker >= 0) lastSpeaker.current = speaker;
    const following = focus && lastSpeaker.current >= 0;
    const seatAngle = Math.max(0,lastSpeaker.current) * Math.PI * 2 / count;
    // Look across the table toward the speaker's face, rather than over their back.
    const destination = following ? seatAngle + Math.PI + .18 : Math.atan2(8, 10);
    const difference = Math.atan2(Math.sin(destination - orbit.current), Math.cos(destination - orbit.current));
    const ease = 1 - Math.exp(-Math.min(delta, .1) * 2.4);
    orbit.current += difference * ease;
    const radius = following ? 8 : Math.hypot(8, 10);
    desired.current.set(Math.sin(orbit.current) * radius, following ? 4.8 : 9, Math.cos(orbit.current) * radius);
    camera.position.lerp(desired.current, ease);
    lookAt.current.set(following ? Math.sin(seatAngle) * 2.7 : 0, following ? 1.35 : .5, following ? Math.cos(seatAngle) * 2.7 : 0);
    target.current.lerp(lookAt.current, ease);
    camera.lookAt(target.current);
  });
  return null;
}
class SceneBoundary extends Component<{children:ReactNode}, {failed:boolean}> {
  state={failed:false};
  static getDerivedStateFromError(){return {failed:true};}
  render(){return this.state.failed ? <div className="scene-fallback">3D rendering is unavailable. The transcript and player status still follow playback.</div> : this.props.children;}
}
type Seat = {name:string;color:string;alive?:boolean;muted?:boolean;voting?:boolean};
export default function MafiaScene({speaker,night,voting,focus,cast=players,privateView=false,roleColor}:{speaker:number;night:boolean;voting:boolean;focus:boolean;cast?:Seat[];privateView?:boolean;roleColor?:string}) {
  return <SceneBoundary><Canvas gl={{ alpha: true }} shadows dpr={[1,1.75]} camera={{position:[8,9,10],fov:43}} fallback={<div className="scene-fallback">Enable WebGL to see the 3D table.</div>}>
        <ambientLight intensity={night ? .5 : 1.2}/>
    <hemisphereLight args={['#d8c7aa','#08151d',night ? .7 : 1.3]}/>
    <spotLight position={[0,9,0]} angle={.68} penumbra={.7} intensity={night ? 100 : 180} color={roleColor ?? (privateView ? '#ff6178' : '#e0bd80')} castShadow shadow-mapSize={[1024,1024]}/>
    <pointLight position={[-5,3,-4]} color="#c99d60" intensity={night ? 18 : 8}/>
    <Suspense fallback={null}>
      <MafiaTable privateView={privateView}/>
      {cast.map((p,i)=><Character3D key={i} index={i} count={cast.length} color={p.color} speaking={speaker===i} voting={p.voting ?? voting} night={night} alive={p.alive} muted={p.muted} privateView={privateView} roleColor={roleColor}/>)}
      <Camera speaker={speaker} focus={focus} count={cast.length}/>
    </Suspense>
  </Canvas></SceneBoundary>;
}
