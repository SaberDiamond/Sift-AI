import {story,type Cast,type Mood} from './activity.ts'

const specialists=['research','document','customer_insights','data'] as const
function frame(label:string,consultant:Mood,...states:Mood[]){
  const roles:Partial<Cast>={consultant}
  specialists.forEach((id,i)=>{roles[id]=states[i]??'Idle'})
  return story('demo',label,roles)
}
export const demo=[
  frame('Fictional case · Reduce missed shifts','Attentive'),
  frame('Briefing · Reviewing assignments','Briefing','Proposed','Proposed','Proposed','Proposed'),
  frame('Assignments approved','Attentive','Waiting','Waiting','Waiting','Waiting'),
  frame('Research and document review underway','Attentive','Working','Working','Waiting','Waiting'),
  frame('Documents delivered · Feedback review begins','Attentive','Working','Completed','Working','Waiting'),
  frame('Research returns · Analytics begins','Attentive','Completed','Completed','Working','Working'),
  frame('Feedback delivered · Checking calculations','Attentive','Completed','Completed','Completed','Working'),
  frame('Delivering reports','Attentive','Completed','Completed','Completed','Completed'),
  frame('Synthesizing findings','Synthesizing','Completed','Completed','Completed','Completed'),
  frame('Fictional decision · Pilot a shift reminder','Decision ready','Completed','Completed','Completed','Completed'),
]
export const durations=[3200,10000,2100,6800,5300,5300,3300,5800,4200,4300]

// Retain the unplayed part of a scene across pauses and visibility changes.
export function demoClock(){
  let scene=-1,generation=-1,remaining=0
  return (index:number,run:number,next:()=>void)=>{
    if(scene!==index||generation!==run){
      scene=index;generation=run;remaining=durations[index]
    }
    const start=Date.now()
    const timer=setTimeout(next,remaining)
    return ()=>{
      clearTimeout(timer)
      remaining=Math.max(0,remaining-(Date.now()-start))
    }
  }
}
