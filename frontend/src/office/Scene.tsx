import {useEffect,useMemo,useRef} from 'react'
import {Canvas,useFrame,useThree} from '@react-three/fiber'
import {Mesh,MeshStandardMaterial,NoToneMapping} from 'three'
import {Studio} from './studio'
import {makeRoom} from './room'
import {makeRobot} from './robots'
import {furnishings} from './furniture'
import {team,type Role} from './team'

import {CameraRig,type Navigation} from './CameraRig'

type Target=Role|'meeting'
interface Props extends Navigation{
  highlight?:Target|null
  select:(id:Target)=>void
  hover:(id:Target|null)=>void
  animate:boolean
  failed:()=>void
}

function Model({select,hover,animate,failed,highlight,...navigation}:Props){
  const {gl,invalidate}=useThree()
  const scene=useMemo(()=>{
    const studio=new Studio()
    const room=makeRoom(studio)
    const meeting=furnishings(studio).meeting()
    studio.batch(meeting)
    const robots=team.map(m=>makeRobot(studio,m))
    for(const object of [room,meeting,...robots.map(r=>r.root)]){
      object.traverse(m=>{
        if(m instanceof Mesh && m.material instanceof MeshStandardMaterial){
          m.castShadow=true
          m.receiveShadow=true
        }
      })
    }
    return {studio,room,meeting,robots}
  },[])
  useEffect(()=>()=>{
    scene.studio.dispose()
  },[scene])
  useEffect(()=>{
    const canvas=gl.domElement
    canvas.addEventListener('webglcontextlost',failed)
    return ()=>canvas.removeEventListener('webglcontextlost',failed)
  },[gl,failed])
  const time=useRef(0)
  useEffect(()=>{
    if(!animate)return
    const timer=window.setInterval(invalidate,1000/26)
    return ()=>clearInterval(timer)
  },[animate,invalidate])
  useFrame((_,delta)=>{
    if(!animate)return
    time.current+=Math.min(delta,.08)
    scene.robots.forEach((bot,i)=>bot.pose(time.current,i*1.71))
  })
  const events=(id:Target)=>({
    onPointerOver:(e:{stopPropagation:()=>void})=>{e.stopPropagation();hover(id)},
    onPointerOut:()=>hover(null),
    onClick:(e:{stopPropagation:()=>void})=>{e.stopPropagation();select(id)},
  })
  const active=team.find(m=>m.id===highlight)
  return <>
    <CameraRig {...navigation}/>
    {active && <mesh position={[active.x,.081,active.z]} rotation={[-Math.PI/2,0,0]}>
      <ringGeometry args={[.69,.74,64]}/>
      <meshBasicMaterial transparent opacity={.85} color={active.color} depthWrite={false}/>
    </mesh>}
    <color attach="background" args={['#c796b7']}/>
    <hemisphereLight args={['#fff0ff','#ffd4cc',1.69]}/>
    <directionalLight position={[-6,11,4]} castShadow shadow-mapSize={[1536,1536]}
      shadow-camera-left={-11} shadow-camera-right={11} shadow-camera-top={10} shadow-camera-bottom={-10}
      shadow-camera-near={.2} shadow-camera-far={32} shadow-normalBias={.025} shadow-radius={3}
      shadow-autoUpdate={false} shadow-needsUpdate={true} intensity={1.85} color="#fff1d8"/>
    <directionalLight position={[5,5,-6]} intensity={2.26} color="#ffc59f"/>
    <pointLight position={[-4,3,1]} color="#ae79ff" intensity={18} distance={7}/>
    <pointLight position={[4,3,-1]} color="#56ffff" intensity={14} distance={6}/>
    <primitive object={scene.room}/>
    <mesh receiveShadow position={[0,.006,0]} rotation={[-Math.PI/2,0,0]}>
      <planeGeometry args={[21,14]}/><shadowMaterial color="#371e55" opacity={.24} depthWrite={false}/>
    </mesh>
    <primitive object={scene.meeting} {...events('meeting')}/>
    {scene.robots.map(({root},i)=><primitive key={team[i].id} object={root} {...events(team[i].id)}/>)}
  </>
}

export default function Scene(props:Props){
  return <Canvas shadows orthographic camera={{position:[0,14.2,20],rotation:[-.541,0,0],near:.1,far:65}}
    frameloop="demand" dpr={[1,1.65]} gl={{antialias:true,alpha:false,powerPreference:'low-power'}}
    onCreated={({gl})=>{gl.toneMapping=NoToneMapping}}>
    <Model {...props}/>
  </Canvas>
}
