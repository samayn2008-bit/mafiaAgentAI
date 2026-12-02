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
function Camera({ speaker, focus }: {speaker:number; focus:boolean}) {
  const target = useRef(new Vector3());
  useFrame(({camera},delta) => {
    const angle=speaker*Math.PI/4;
    const desired=focus ? new Vector3(Math.sin(angle)*7.8,5.8,Math.cos(angle)*7.8) : new Vector3(8,9,10);
    camera.position.lerp(desired,1-Math.exp(-delta*2));
    target.current.lerp(focus ? new Vector3(Math.sin(angle),1,Math.cos(angle)) : new Vector3(0,.5,0),1-Math.exp(-delta*2));
    camera.lookAt(target.current);
  });
  return null;
}
class SceneBoundary extends Component<{children:ReactNode}, {failed:boolean}> {
  state={failed:false};
  static getDerivedStateFromError(){return {failed:true};}
  render(){return this.state.failed ? <div className="scene-fallback">3D rendering is unavailable in this browser. Try a browser with WebGL enabled. You can still explore the mock event controls.</div> : this.props.children;}
}
export default function MafiaScene({speaker,night,voting,focus}:{speaker:number;night:boolean;voting:boolean;focus:boolean}) {
  return <SceneBoundary><Canvas gl={{ alpha: true }} shadows dpr={[1,1.75]} camera={{position:[8,9,10],fov:43}} fallback={<div className="scene-fallback">Enable WebGL to see the 3D table.</div>}>
        <ambientLight intensity={night ? .5 : 1.2}/>
    <hemisphereLight args={['#b5c9e4','#4d3e30',night ? .7 : 1.3]}/>
    <spotLight position={[0,9,0]} angle={.68} penumbra={.7} intensity={night ? 100 : 180} color="#ffe2b0" castShadow shadow-mapSize={[1024,1024]}/>
    <pointLight position={[-5,3,-4]} color="#719fd5" intensity={night ? 18 : 8}/>
    <Suspense fallback={null}>
      <MafiaTable/>
      {players.map((p,i)=><Character3D key={p.name} index={i} color={p.color} speaking={speaker===i} voting={voting} night={night}/>)}
      <Camera speaker={speaker} focus={focus}/>
    </Suspense>
  </Canvas></SceneBoundary>;
}
