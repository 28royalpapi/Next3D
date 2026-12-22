import { Canvas, useFrame } from '@react-three/fiber';
import { OrbitControls, Edges } from '@react-three/drei';
import { useEffect, useRef, useState } from 'react';
import type { Group } from 'three';
import { images } from './visuals';
const palette = { chalk:'#e8e6df', slab:'#f5f3ed', glass:'#69aeb7', frame:'#253a42', garden:'#a8ae88', grid:'#9ca9a3' };
function Block({p,s,glass=false}:{p:[number,number,number];s:[number,number,number];glass?:boolean}){return <mesh position={p} castShadow receiveShadow><boxGeometry args={s}/><meshStandardMaterial color={glass?palette.glass:palette.slab} roughness={glass?.2:.8} metalness={glass?.2:0} transparent={glass} opacity={glass?.52:1}/><Edges color={palette.frame} threshold={20}/></mesh>}
function Building({moving,onReady}:{moving:boolean;onReady:()=>void}) {
 const ref=useRef<Group>(null); const ready=useRef(false);
 useFrame((state)=>{if(!ready.current){ready.current=true;onReady()} if(ref.current && moving) ref.current.rotation.y=Math.sin(state.clock.elapsedTime*.12)*.09 + Math.min(window.scrollY/8000,.18)});
 return <group ref={ref}>
 <Block p={[0,-.12,0]} s={[10,.24,8]}/><Block p={[0,.06,0]} s={[8,.15,6]}/>
 <Block p={[-2.4,1.05,-1.6]} s={[2.7,1.9,2.4]}/><Block p={[2.3,1.05,-1.7]} s={[2.8,1.9,2.4]}/><Block p={[-3.7,1.05,1]} s={[.15,1.9,3]}/>
 <Block p={[-1.4,1.05,2.65]} s={[4.5,1.9,.08]} glass/><Block p={[3.6,1.05,.9]} s={[.08,1.9,3.5]} glass/>
 <Block p={[0,2.08,0]} s={[8.3,.22,6.3]}/><Block p={[-.8,3.15,-1]} s={[4.8,1.9,2.6]}/><Block p={[-.8,3.15,.35]} s={[4.8,1.9,.06]} glass/><Block p={[-.8,4.2,-1]} s={[5.1,.2,3.1]}/>
 <Block p={[1.9,2.65,1.4]} s={[.05,1.05,2.2]} glass/><Block p={[-.9,2.65,2.5]} s={[5.6,1.05,.05]} glass/>
 {Array.from({length:10},(_,i)=><Block key={i} p={[-.5,.16+i*.18,-.9+i*.2]} s={[1,.16,.3]}/>)}
 <Block p={[3.1,.13,1.1]} s={[1.5,.08,1.7]}/><mesh position={[3.1,.75,1.1]}><cylinderGeometry args={[.07,.1,1.3,8]}/><meshStandardMaterial color={palette.frame}/></mesh><mesh position={[3.1,1.55,1.1]}><icosahedronGeometry args={[.75,1]}/><meshStandardMaterial color={palette.garden} roughness={1}/></mesh>
 <gridHelper args={[16,24,palette.grid,palette.grid]} position={[0,-.26,0]}/>
 </group>
}
export default function Maquette(){const [enabled,setEnabled]=useState(false);const [moving,setMoving]=useState(false);const [ready,setReady]=useState(false); const [visible,setVisible]=useState(true);const host=useRef<HTMLDivElement>(null);
 useEffect(()=>{const media=window.matchMedia('(prefers-reduced-motion: reduce)');const mobile=window.matchMedia('(max-width: 767px)');let supported=false;try{const c=document.createElement('canvas');supported=!!c.getContext('webgl2')}catch{}setEnabled(supported&&!mobile.matches);setMoving(!media.matches);const update=()=>setMoving(!media.matches);media.addEventListener('change',update);const observer=new IntersectionObserver(([entry])=>setVisible(entry?.isIntersecting??false));if(host.current)observer.observe(host.current);return()=>{observer.disconnect();media.removeEventListener('change',update)}},[]);
 return <div ref={host} className="maquette" data-scene-ready={ready || !enabled ? 'true':'false'}>{!enabled?<img src={images.bim} alt="Static isometric villa model showing the ground floor, upper level and open courtyard" width="1100" height="825"/>:<><Canvas shadows dpr={[1,1.3]} frameloop={visible?'always':'never'} orthographic camera={{position:[10,8,11],zoom:44}} gl={{antialias:true,alpha:true}} fallback={<img src={images.bim} alt="Isometric architectural model"/>}><ambientLight intensity={1.6}/><directionalLight position={[4,10,6]} intensity={3} castShadow shadow-mapSize={[1024,1024]}/><Building moving={moving} onReady={()=>setReady(true)}/><OrbitControls enableZoom={false} enablePan={false} minPolarAngle={.4} maxPolarAngle={1.35}/></Canvas><button className="motion-control mono" onClick={()=>setMoving(!moving)}>{moving?'Pause motion':'Resume motion'}</button></>}<span className="model-note mono">{enabled?'DRAG TO ORBIT · SCROLL TO EXPLORE':'ISOMETRIC VIEW'} / CONCEPT MAQUETTE</span></div>
}