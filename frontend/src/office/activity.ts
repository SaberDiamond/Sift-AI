import type {Activity,Summary} from '../types/cases'
import type {Saved,Task,Workflow} from '../types/workflow'
import {team,type Role} from './team.ts'

export type Mood='Idle'|'Attentive'|'Briefing'|'Proposed'|'Waiting'|'Working'|'Completed'|'Failed'|'Skipped'|'Rejected'|'Interrupted'|'Synthesizing'|'Decision ready'|'Unknown'
export type Cast=Record<Role,Mood>
export interface Story{
  key:string
  stage:string
  cast:Cast
  tasks:Task[]
  events:Activity['events']
  view:string
  ready:boolean
}
export function story(key='',stage='Office at rest',roles:Partial<Cast>={},view='overview'):Story{
  return {key,stage,view,ready:roles.consultant==='Decision ready',events:[],tasks:[],
    cast:{consultant:'Idle',research:'Idle',document:'Idle',customer_insights:'Idle',data:'Idle',...roles}}
}
export function unavailable(key:string){
  const state=story(key,'Saved activity unavailable',{},'activity')
  for(const m of team)state.cast[m.id]='Unknown'
  return state
}
const rank:Mood[]=['Idle','Rejected','Skipped','Completed','Waiting','Proposed','Failed']
export function adapt(c:Summary,a:Activity,w?:Workflow,saved:Saved[]=[]):Story{
  const key=c.case_id
  if(a.case_id!==key||a.workflow_id!==c.workflow_id||w&&(w.case_id!==key||w.workflow_id!==a.workflow_id))return unavailable(key)
  const pending=a.pending.filter(p=>p.status==='pending')
  const review=pending.find(p=>p.stage==='review')
  const stopped=c.interrupted||w?.status==='interrupted'||a.pending.some(p=>p.status==='interrupted')
  const state=story(key,c.status==='clarifying'?'Clarification needed':c.status==='review'?'Review Case Brief':
    c.has_plan?'Plan available':'Brief approved',{consultant:'Attentive'},c.status==='approved'?'plan':'consultant')
  state.events=a.events
  state.tasks=w?.tasks??[]
  const {cast}=state
  for(const t of state.tasks){
    const role=t.capability
    if(role==='review_only'||role==='consultant')continue
    const mood:Mood=t.status==='rejected'?'Rejected':t.status==='skipped'?'Skipped':
      t.status==='proposed'?'Proposed':!t.approved?'Unknown':
      t.status==='completed'?'Completed':t.status==='failed'?'Failed':'Waiting'
    if(mood==='Unknown'||rank.indexOf(mood)>rank.indexOf(cast[role]))cast[role]=mood
  }
  const stage=(label:string,mood:Mood,view:string)=>{
    state.stage=label;state.view=view;cast.consultant=mood
    return state
  }
  const operation=review??a.pending.find(p=>p.stage==='review'&&p.status==='interrupted')
  if(operation){
    if(!w)for(const m of team)cast[m.id]='Unknown'
    const events=a.events.filter(e=>e.created_at>=operation.started_at&&e.task_id&&e.agent&&
      (e.stage==='execution'||e.stage==='task'))
    // Legacy serial reviews only emit starts. Per-task streams also record waiting and terminal outcomes.
    const perTask=events.some(e=>e.stage==='execution'&&e.outcome!=='started')
    const latest=events.filter(e=>e.stage==='execution').at(-1)
    const byTask=new Map(events.map(e=>[e.task_id,e]))
    const priority:Mood[]=['Skipped','Completed','Failed','Waiting','Interrupted','Working']
    for(const role of team.slice(1)){
      let current:Mood|undefined
      for(const event of byTask.values()){
        if(event.agent!==role.id||(!perTask&&event!==latest))continue
        const task=state.tasks.find(t=>t.task_id===event.task_id)
        if(task&&(task.capability!==role.id||!['approved','proposed'].includes(task.status)))continue
        const mood=event.outcome==='started'?(stopped?'Interrupted':'Working'):
          event.outcome==='waiting'?'Waiting':event.outcome==='completed'?'Completed':
          event.outcome==='failed'?'Failed':event.outcome==='skipped'?'Skipped':undefined
        if(mood&&(!current||priority.indexOf(mood)>priority.indexOf(current)))current=mood
      }
      if(current)cast[role.id]=current
    }
  }
  if(stopped){
    for(const m of team)if(a.pending.some(p=>p.status==='interrupted'&&p.stage===m.id))cast[m.id]='Interrupted'
    return stage('Workflow interrupted','Interrupted','activity')
  }
  if(review){
    return stage(Object.values(cast).includes('Working')?'Investigation active':'Review in progress','Attentive','activity')
  }
  if(w?.status==='awaiting_review')return stage('Task approval needed','Briefing','plan')
  if(w?.status==='awaiting_verification')return stage('Verify measurements','Attentive','plan')
  if(w?.status==='finished'){
    for(const m of team)if(pending.some(p=>p.stage===m.id)&&m.id!=='consultant')cast[m.id]='Working'
    if(pending.some(p=>p.stage==='consultant'))return stage('Synthesizing','Synthesizing','activity')
    if(Object.values(cast).includes('Working'))return stage('Interpreting evidence','Attentive','activity')
    if(saved.some(d=>!d.stale&&d.result&&d.decision_id===c.decision_id)){
      state.ready=true
      return stage('Decision Brief Ready','Decision ready','decisions')
    }
    if(Object.values(cast).includes('Failed'))return stage('Review failed tasks','Attentive','activity')
    return stage('Review findings','Attentive','decisions')
  }
  if(c.workflow_id&&!w)return unavailable(key)
  if(pending.length)return stage('Operation pending','Attentive','activity')
  return state
}
export function destination(s:Story,role?:Role){
  const tab=!role?s.view:role==='consultant'?(s.ready?'decisions':s.view==='activity'?'activity':'consultant'):
    ['Proposed','Waiting'].includes(s.cast[role])?'plan':'activity'
  return '/workspace/'+encodeURIComponent(s.key)+'?view='+tab
}
export function finding(t:Task){
  if(!t.approved||t.status!=='completed')return ''
  return (t.result?.summary||t.result?.themes?.[0]?.topic||t.result?.findings?.[0]?.evidence||
    (t.value!=null?String(t.value):'')).slice(0,115)
}
