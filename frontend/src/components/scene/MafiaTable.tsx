export default function MafiaTable({ privateView = false }: { privateView?: boolean }) {
  const signal = privateView ? '#ff3658' : '#d7a65b';
  return <group>
    <mesh position={[0,.96,0]} receiveShadow castShadow><cylinderGeometry args={[2.63,2.63,.24,96]}/><meshStandardMaterial color="#18140f" metalness={.75} roughness={.32}/></mesh>
    <mesh position={[0,1.088,0]} receiveShadow><cylinderGeometry args={[2.48,2.48,.035,96]}/><meshStandardMaterial color="#201a12" metalness={.55} roughness={.42}/></mesh>
    <mesh position={[0,.44,0]} castShadow><cylinderGeometry args={[.48,.78,.92,24]}/><meshStandardMaterial color="#100e0b" metalness={.7} roughness={.4}/></mesh>
    {[2.18, 2.35, .54].map((radius, i) => <mesh key={i} rotation={[-Math.PI/2,0,0]} position={[0,1.11+i*.001,0]}><ringGeometry args={[radius,radius+.014,96]}/><meshStandardMaterial color={signal} emissive={signal} emissiveIntensity={1.6} toneMapped={false}/></mesh>)}
    {Array.from({length:8},(_,i) => { const a=i*Math.PI/4; return <group key={i} position={[Math.sin(a)*1.88,1.12,Math.cos(a)*1.88]} rotation={[0,a,0]}>
      <mesh rotation={[-Math.PI/2,0,0]}><planeGeometry args={[.29,.18]}/><meshStandardMaterial color="#34291b" emissive={signal} emissiveIntensity={.24} metalness={.7}/></mesh>
    </group>; })}
    <pointLight position={[0,1.35,0]} color={signal} intensity={2} distance={5}/>
  </group>;
}
