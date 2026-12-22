import {team,type Role} from './team.ts'

export const views={
  overview:'Office Overview',meeting:'Meeting Area',stations:'Workstations',lounge:'Lounge',
}
export type View=keyof typeof views
export type Shot=View|Role
const overview={x:0,y:14.2-20*Math.tan(.541),z:0,yaw:0,pitch:.541,zoom:1,shift:0}
export type Pose=typeof overview
export const height=17.85/1.675
export const clamp=(v:number,min:number,max:number)=>Math.min(max,Math.max(min,v))

export function shot(name:Shot,width:number):Pose{
  switch(name){
    case 'overview':return {...overview}
    case 'meeting':return {...overview,z:1.14,y:1.41,zoom:1.34,yaw:-.065,pitch:.68}
    case 'stations':return {...overview,y:1.53,z:.42,yaw:width<540?.025:.18,pitch:.76,zoom:width<540?1:1.035}
    case 'lounge':return {...overview,y:1.54,z:-4.24,yaw:-.075,pitch:.69,zoom:1.58}
  }
  const member=team.find(m=>m.id===name)!
  const boss=name==='consultant'
  return {x:member.x,y:boss?1.58:1.09,z:member.z,yaw:boss?.13:-Math.sign(member.x)*.25,
    pitch:boss?.52:.42,zoom:boss?2.32:3.05,shift:width>=745?Math.min(.21,160/width):0}
}

export function approach(current:Pose,goal:Pose,seconds:number,reduced:boolean){
  const fraction=reduced?1:1-Math.exp(-Math.min(seconds,.05)*11)
  let moving=false
  for(const key of Object.keys(goal) as (keyof Pose)[]){
    const diff=goal[key]-current[key]
    if(reduced||Math.abs(diff)<.0002)current[key]=goal[key]
    else {current[key]+=diff*fraction;moving=true}
  }
  return moving
}

export function rotate(p:Pose,dx:number,dy:number){
  p.yaw=clamp(p.yaw-dx*.004,-.48,.48)
  p.pitch=clamp(p.pitch+dy*.0035,.39,.88)
}
export function zoom(p:Pose,factor:number){
  p.zoom=clamp(p.zoom*factor,1,3.6)
}
export function pan(p:Pose,dx:number,dy:number){
  const right=dx*Math.cos(p.yaw),forward=dy/Math.sin(p.pitch)
  p.x=clamp(p.x-right+forward*Math.sin(p.yaw),-5.9,5.9)
  p.z=clamp(p.z+dx*Math.sin(p.yaw)+forward*Math.cos(p.yaw),-5.1,4.1)
}
// Reduce free pan near overview and ease in tighter framing at oblique angles.
export function framing(p:Pose,aspect:number){
  const turn=Math.abs(p.yaw)
  const scale=Math.max(p.zoom,1+Math.max(0,turn-.18)*1.24,
    1+Math.max(0,.53-p.pitch)*2.2)
  const span=height/scale
  const limit=Math.min(5.9,Math.max(0,10.52-span*aspect/2-5*turn))
  const back=Math.max(0,Math.min(5.1,(scale-1)*6+1))
  const front=Math.min(4.1,7.9-Math.max(0,span/2-p.y*Math.cos(p.pitch))/Math.sin(p.pitch)-turn*3)
  return {scale,x:clamp(p.x,-limit,limit),z:clamp(p.z,-back,front)}
}

export function dragged(distance:number,count:number){
  return distance>5||count>1
}
