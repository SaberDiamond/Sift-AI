import {useEffect,useMemo,useRef} from 'react'
import {Canvas,useFrame,useThree} from '@react-three/fiber'
import {Mesh,MeshStandardMaterial,NoToneMapping} from 'three'
import {mover} from './movement'
import type {Story} from './activity'
import {Studio,group} from './studio'
import {makeRoom} from './room'
import {makeRobot} from './robots'
import {furnishings} from './furniture'
import {team,type Role} from './team'

import {CameraRig,type Navigation} from './CameraRig'

type Target=Role|'meeting'
interface Props extends Navigation{
  generation:number
  story:Story
  frozen:boolean
  highlight?:Target|null
  select:(id:Target)=>void
  hover:(id:Target|null)=>void
  animate:boolean
  failed:()=>void
}

function Model({select,hover,animate,failed,highlight,story,generation,frozen,...navigation}:Props){
  const {gl,invalidate}=useThree()
  const scene=useMemo(()=>{
    const studio=new Studio()
    const room=makeRoom(studio)
    const meeting=furnishings(studio).meeting()
    studio.batch(meeting)
    const robots=team.map(m=>{
      const bot=makeRobot(studio,m)
      const marker=group(bot.root,0,m.id==='consultant'?2.69:2.74,0)
      const badge=studio.drum(marker,studio.glow(m.color),0,0,0,.212,.051)
      badge.rotation.x=Math.PI/2
      const icon=studio.panel(marker,studio.glow('#ffffff'),0,0,.03,.36,.36)
      const accent=studio.ring(bot.root,studio.glow(m.color),0,.057,0,.69)
      accent.rotation.x=-Math.PI/2
      const desk=group(room,Math.sign(m.x)*6.706,0,m.z-.86,-Math.sign(m.x)*.664)
      const strip=studio.box(desk,studio.glow(m.color),0,1.4,-.175,1.73,.056,.08)
      strip.visible=false
      return {...bot,marker,icon,badge,accent,strip,advance:mover(m)}
    })
    const ottoman=group(room,-3.19,0,-4.19)
    studio.drum(ottoman,'#63577f',0,.33,0,.488,.58)
    studio.drum(ottoman,'#ae97cb',0,.632,0,.51,.18)
    studio.pool(ottoman,0,0,1.53,1.4)
    const beam=studio.ring(meeting,studio.glow('#82ffff'),.89,1.16,-.08,.76)
    beam.rotation.x=-Math.PI/2
    const speech=group(room,team[0].x+.51,3.69,team[0].z)
    const bubble=studio.art('discussion',256,150,c=>{
      c.fillStyle='#fffaff';c.beginPath();c.roundRect(3,3,250,119,56);c.fill()
      c.beginPath();c.moveTo(57,99);c.lineTo(40,147);c.lineTo(105,106);c.fill()
    })
    studio.panel(speech,bubble,0,0,0,1.14,.67)
    const dots=[-1,0,1].map(n=>studio.ball(speech,studio.glow(n===0?'#318c93':'#6551cc'),n*.238,.06,.014,.119))
    const positions=robots.map(bot=>bot.root.position)
    for(const object of [room,meeting,...robots.map(r=>r.root)]){
      object.traverse(m=>{
        if(m instanceof Mesh && m.material instanceof MeshStandardMaterial){
          m.castShadow=object===room||object===meeting
          m.receiveShadow=true
        }
      })
    }
    const seal=studio.panel(meeting,studio.art('decision-seal',256,160,c=>{
      c.fillStyle='#252452';c.beginPath();c.roundRect(3,3,250,154,23);c.fill()
      c.lineWidth=6;c.strokeStyle='#89fff0';c.stroke()
      c.beginPath();c.arc(62,80,34,0,Math.PI*2);c.stroke()
      c.stroke(new Path2D('M44 80L58 94L82 65'))
      c.fillStyle='#d5caff'
      for(const [i,w] of [100,84,65].entries())c.fillRect(122,54+i*23,w,7)
    }),.887,1.817,-.046,1.66,1.065)
    seal.rotation.set(-.264,-.173,0)
    return {ottoman,seal,studio,room,meeting,robots,positions,beam,speech,dots}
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
  const reception=useRef(0)
  useEffect(()=>{
    if(!animate)return
    const timer=window.setInterval(invalidate,1000/26)
    return ()=>clearInterval(timer)
  },[animate,invalidate])
  useFrame(({camera},delta)=>{
    const dt=animate?Math.min(.07,delta):0
    time.current+=dt
    const t=time.current
    const rest=!story.key
    scene.ottoman.visible=rest
    const boss=story.cast.consultant
    const thinking=boss==='Synthesizing'
    scene.seal.visible=story.ready
    scene.beam.visible=['Briefing','Synthesizing','Decision ready'].includes(boss)
    scene.beam.scale.set(.83+.08*Math.sin(t*3),.31,.8)
    let receiving=0
    scene.robots.forEach((bot,i)=>{
      const m=team[i],status=story.cast[m.id]
      const pose=bot.advance(story.stage==='Checking activity…'||story.stage==='Saved activity unavailable'?'loading':story.key==='demo'?'demo'+generation:story.key,status,dt,!animate&&!frozen,navigation.request.name===m.id)
      const lounge=rest&&m.id==='research'
      bot.root.position.set(lounge?scene.ottoman.position.x:pose.x,bot.root.position.y,lounge?scene.ottoman.position.z:pose.z)
      bot.root.rotation.y=pose.yaw
      bot.pose(t,i*1.71,pose.walk,pose.stride,pose.work,pose.present,pose.wave,pose.sit,i?0:reception.current,Number(thinking&&!i),rest&&status==='Idle',navigation.reduced)
      if(i&&pose.report)receiving=Math.max(receiving,pose.sit+.55*pose.wave)
      bot.accent.visible=m.id===highlight||status==='Working'
      bot.strip.visible=i!==0&&status==='Working'
      bot.strip.scale.x=m.id==='data'?.46:m.id==='customer_insights'?.74:1.48
      bot.strip.position.x=m.id==='data'?.62*Math.sin(t*2):m.id==='customer_insights'?.25*Math.sin(t*3):0
      bot.strip.position.y=2.15+.396*Math.sin(t*(2+i*.35))
      bot.strip.position.z=.015
      if(!i){
        scene.speech.visible=pose.present>.01&&status!=='Decision ready'
        scene.speech.quaternion.copy(camera.quaternion)
        scene.speech.scale.setScalar(pose.present)
        scene.dots.forEach((dot,j)=>{dot.position.y=.06+.083*Math.max(0,Math.sin(6*t-j*.94))})
      }
      bot.marker.visible=(i!==0||!scene.speech.visible)&&!['Idle','Unknown','Rejected','Skipped'].includes(status)
      bot.marker.rotation.set(-.45,-pose.yaw,0,'YXZ')
      bot.marker.position.y=(i?2.68+.41*pose.sit:2.73)+.04*Math.sin(t*2+i)
      bot.marker.scale.setScalar(pose.report?1.23:1)
      const warning=['Failed','Interrupted'].includes(status)
      const sign=warning?'!':pose.report?'▤':status==='Completed'||status==='Decision ready'?'✓':
        status==='Working'||status==='Synthesizing'?'•••':status==='Waiting'?'Ⅱ':status==='Proposed'?'?':'◇'
      bot.badge.material=scene.studio.glow(warning?'#ffb441':m.color)
      bot.icon.material=scene.studio.art('state'+sign,96,96,c=>{
        c.fillStyle='#191535';c.font='bold 74px sans-serif';c.textAlign='center';c.textBaseline='middle'
        c.fillText(sign,48,50,86)
      })
    })
    reception.current=animate||frozen?reception.current+(receiving-reception.current)*(1-Math.exp(-dt*5)):0
  },-2)
  const events=(id:Target)=>({
    onPointerOver:(e:{stopPropagation:()=>void})=>{e.stopPropagation();hover(id)},
    onPointerOut:()=>hover(null),
    onClick:(e:{stopPropagation:()=>void})=>{e.stopPropagation();select(id)},
  })
  return <>
    <CameraRig {...navigation} positions={scene.positions}/>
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
  return <Canvas shadows="percentage" orthographic camera={{position:[0,14.2,20],rotation:[-.541,0,0],near:.1,far:65}}
    frameloop="demand" dpr={[1,1.65]} gl={{antialias:true,alpha:false,powerPreference:'low-power'}}
    onCreated={({gl})=>{gl.toneMapping=NoToneMapping}}>
    <Model {...props}/>
  </Canvas>
}
