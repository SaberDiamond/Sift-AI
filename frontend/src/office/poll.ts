import {api} from '../api/cases.ts'
import type {Summary,Activity} from '../types/cases'
import type {Workflow,Saved} from '../types/workflow'
import {adapt,unavailable,type Story} from './activity.ts'

export async function readStory(id:string,signal:AbortSignal){
  const bounded=AbortSignal.any([signal,AbortSignal.timeout(12000)])
  const get=<T>(path:string)=>api<T>(path,'GET',undefined,undefined,bounded)
  const c=(await get<Summary[]>('/cases')).find(item=>item.case_id===id)
  if(!c)return unavailable(id)
  const activity=await get<Activity>('/cases/'+encodeURIComponent(id)+'/activity')
  const url='/workflows/'+encodeURIComponent(c.workflow_id??'')
  // The workflow GET shares a lock with review. Activity is readable while the lock is held.
  const flow=c.workflow_id&&!activity.pending.some(p=>p.stage==='review'&&p.status==='pending')?
    await get<Workflow>(url):undefined
  const saved=c.decision_id&&flow?.status==='finished'?await get<Saved[]>(url+'/decisions'):[]
  return adapt(c,activity,flow,saved)
}

export function subscribe(id:string,publish:(s:Story)=>void,read=readStory){
  const controller=new AbortController()
  let timer:ReturnType<typeof setTimeout>,last=''
  async function tick(){
    const next=await read(id,controller.signal).catch(()=>unavailable(id))
    if(controller.signal.aborted)return
    const stamp=JSON.stringify(next)
    if(stamp!==last){last=stamp;publish(next)}
    timer=setTimeout(tick,next.stage==='Review in progress'||Object.values(next.cast).includes('Working')?1200:4500)
  }
  void tick()
  return ()=>{controller.abort();clearTimeout(timer)}
}
