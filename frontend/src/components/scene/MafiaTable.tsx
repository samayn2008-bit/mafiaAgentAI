export default function MafiaTable() {
  return <group>
    <mesh position={[0,.96,0]} receiveShadow castShadow><cylinderGeometry args={[2.63,2.63,.24,96]}/><meshStandardMaterial color="#38251d" roughness={.38}/></mesh>
    <mesh position={[0,1.088,0]} receiveShadow><cylinderGeometry args={[2.48,2.48,.035,96]}/><meshStandardMaterial color="#573321" roughness={.52}/></mesh>
    <mesh position={[0,.44,0]} castShadow><cylinderGeometry args={[.48,.78,.92,24]}/><meshStandardMaterial color="#241710" roughness={.48}/></mesh>
    <mesh rotation={[-Math.PI/2,0,0]} position={[0,1.11,0]}><ringGeometry args={[2.16,2.19,96]}/><meshStandardMaterial color="#c29a55" metalness={.62} roughness={.32}/></mesh>
    <mesh rotation={[-Math.PI/2,0,0]} position={[0,1.112,0]}><ringGeometry args={[.52,.55,96]}/><meshStandardMaterial color="#c29a55" metalness={.65} roughness={.3}/></mesh>
    {Array.from({length:8},(_,i) => { const a=i*Math.PI/4; return <group key={i} position={[Math.sin(a)*1.96,1.12,Math.cos(a)*1.96]} rotation={[0,a,0]}>
      <mesh rotation={[-Math.PI/2,0,.12]} receiveShadow><boxGeometry args={[.22,.34,.015]}/><meshStandardMaterial color="#e9dfca"/></mesh>
      <mesh position={[.22,.08,0]}><cylinderGeometry args={[.055,.045,.16,16]}/><meshStandardMaterial color="#c4a66d" metalness={.65} roughness={.3}/></mesh>
    </group>; })}
  </group>;
}
