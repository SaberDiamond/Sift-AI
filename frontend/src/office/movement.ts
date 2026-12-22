import type {Member} from './team.ts'
import type {Mood} from './activity.ts'

export const tableZ=1.13
const ease=(v:number)=>v*v*(3-2*v)
const angle=(v:number)=>Math.atan2(Math.sin(v),Math.cos(v))

export function seat(m:Member,radius=3.48){
  const a=Math.sign(m.x)*(m.z>0?.81:Math.PI-.81)
  return {x:Math.sin(a)*radius,z:tableZ+Math.cos(a)*radius,yaw:a+Math.PI}
}
const sits=(s:Mood)=>s==='Proposed'||s==='Completed'
export function mark(m:Member,status:Mood){
  const side=Math.sign(m.x)
  if(m.id==='consultant')return {x:m.x,z:m.z,yaw:.14}
  if(sits(status))return seat(m,3.36)
  if(status==='Waiting')return seat(m,2.7)
  if(status==='Idle'&&m.id==='research')return {x:-3.14,z:-3.55,yaw:.63}
  return {x:m.x,z:m.z,yaw:side*(status==='Working'?1.98:-.36)}
}

// A reversible lane per specialist. The last waypoint is in front of the seat.
// Reversing a task mid-step retraces the same clear aisle.
function lane(m:Member){
  const side=Math.sign(m.x),z=tableZ+(m.z>0?1.03:-1.03)
  const points=[mark(m,'Idle'),mark(m,'Working'),{x:side*3.93,z},{x:side*2.65,z},seat(m,2.7)]
  const stops=[0]
  for(let i=1;i<points.length;i++)
    stops.push(stops[i-1]+Math.hypot(points[i].x-points[i-1].x,points[i].z-points[i-1].z))
  return {points,stops}
}

export function mover(m:Member){
  const boss=m.id==='consultant'
  const {points,stops}=lane(m)
  let key:string|undefined,last:Mood='Idle',speed=0,stride=0,work=0,present=0,elapsed=10
  let distance=0,lower=0,walk=0
  const pos=mark(m,'Idle')
  return (id:string,status:Mood,dt:number,snap:boolean,inspect:boolean)=>{
    const fresh=key!==id
    const goal=mark(m,status)
    const seated=!boss&&sits(status)
    const destination=boss||status==='Idle'?0:seated||status==='Waiting'?stops[4]:stops[1]
    if(fresh||snap){
      Object.assign(pos,goal)
      speed=walk=0;elapsed=10;distance=destination;lower=Number(seated)
    }else if(last!==status)elapsed=0
    key=id;last=status
    const report=status==='Completed'||status==='Decision ready'
    const hold=status==='Unknown'||(!boss&&report&&elapsed<.74)
    const direction=Math.sign(destination-distance)
    const travel=direction!==0&&!hold&&lower===0
    let yaw=goal.yaw
    if(travel){
      const i=direction>0?stops.findIndex(d=>d>distance):stops.findIndex(d=>d>=distance)-1
      const next=points[i]
      yaw=Math.atan2(next.x-pos.x,next.z-pos.z)
      const remaining=Math.abs(stops[i]-distance)
      const aligned=Math.abs(angle(yaw-pos.yaw))<.24
      speed=aligned?Math.min(speed+dt*6,2.02,Math.sqrt(10*remaining)):0
      const step=Math.min(remaining,speed*dt)
      pos.x+=(next.x-pos.x)*step/remaining
      pos.z+=(next.z-pos.z)*step/remaining
      distance=step===remaining?stops[i]:distance+direction*step
      stride+=step*10
    }else{
      speed=0
      if(hold)yaw=pos.yaw
      else if(lower>0)yaw=seat(m).yaw
      else if(inspect&&!seated)yaw=-Math.sign(m.x)*.24
    }
    const turn=angle(yaw-pos.yaw)
    pos.yaw+=snap||fresh?turn:Math.sign(turn)*Math.min(Math.abs(turn),dt*6.5)
    if(!boss&&!hold&&!travel){
      if(!seated)lower=Math.max(0,lower-dt*1.4)
      else if(Math.abs(turn)<.08)lower=Math.min(1,lower+dt*1.23)
    }
    const sit=ease(lower)
    if(!boss&&distance===stops[4]){
      const place=seat(m,2.7+.66*ease(Math.max(0,(lower-.33)/.67)))
      pos.x=place.x;pos.z=place.z
    }
    elapsed+=dt
    const blend=snap||fresh?1:1-Math.exp(-dt*10)
    walk+=(speed/2.02-walk)*blend
    work+=((status==='Working'&&!travel&&!lower&&Math.abs(turn)<.18?1:0)-work)*blend
    present+=(Number(['Briefing','Synthesizing','Decision ready'].includes(status))-present)*blend
    const wave=report||status==='Waiting'?Math.sin(Math.PI*Math.min(1,elapsed/.84)):0
    return {...pos,walk,stride,work,present,wave,sit,report:report&&elapsed<5.6}
  }
}
