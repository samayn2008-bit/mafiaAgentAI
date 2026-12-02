import { useRef } from 'react';
import { useFrame } from '@react-three/fiber';
import { Group } from 'three';
export default function Character3D({ index, color, speaking, voting, night }: { index: number; color: string; speaking: boolean; voting: boolean; night: boolean }) {
  const body = useRef<Group>(null);
  const angle = index * Math.PI / 4;
  useFrame(({ clock }) => {
    if (body.current) body.current.position.y = speaking ? Math.sin(clock.elapsedTime * 5) * .035 : Math.sin(clock.elapsedTime * 1.5 + index) * .008;
  });
  return <group position={[Math.sin(angle) * 3.35, 0, Math.cos(angle) * 3.35]} rotation={[0, angle, 0]}>
    <mesh position={[0,.45,.15]} castShadow><boxGeometry args={[.82,.16,.85]}/><meshStandardMaterial color="#252a35"/></mesh>
    <mesh position={[0,.87,.48]} castShadow><boxGeometry args={[.82,.94,.14]}/><meshStandardMaterial color="#252a35"/></mesh>
    {[-.29,.29].map(x => <mesh key={x} position={[x,.2,.3]}><cylinderGeometry args={[.035,.035,.4,8]}/><meshStandardMaterial color="#777b80"/></mesh>)}
    <group ref={body}>
      <mesh position={[0,.93,0]} castShadow><cylinderGeometry args={[.27,.38,.8,12]}/><meshStandardMaterial color={color} roughness={.7}/></mesh>
      <mesh position={[0,1.57,0]} castShadow><sphereGeometry args={[.29,24,20]}/><meshStandardMaterial color={['#d6a481','#9b6b50','#e2b89c','#b98261'][index%4]}/></mesh>
      <mesh position={[0,1.75,.035]}><sphereGeometry args={[.27,20,12,0,Math.PI*2,0,Math.PI/2]}/><meshStandardMaterial color={index%2 ? '#272128' : '#49382d'}/></mesh>
      {[-.105,.105].map(x => <mesh key={x} position={[x,1.6,-.26]}><sphereGeometry args={[.028,8,8]}/><meshStandardMaterial color="#25202b"/></mesh>)}
      {[-1,1].map(side => <mesh key={side} position={[side*.35,1.02,-.18]} rotation={[voting ? -.95 : -.4,0,side*.15]} castShadow><capsuleGeometry args={[.095,.42,6,10]}/><meshStandardMaterial color={color}/></mesh>)}
    </group>
    <mesh rotation={[-Math.PI/2,0,0]} position={[0,.02,0]}><ringGeometry args={[.48,.53,48]}/><meshBasicMaterial color={speaking ? '#e5ba76' : color} transparent opacity={speaking ? .95 : .25}/></mesh>
    {speaking && <pointLight position={[0,2,-.5]} color="#ffcf89" intensity={night ? 3 : 1.4} distance={4}/>}
  </group>;
}
