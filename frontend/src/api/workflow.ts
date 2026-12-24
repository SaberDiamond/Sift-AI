import {api} from './cases.ts'
import type {Agent,CaseView,Preferences} from '../types/cases.ts'
import type {Workflow,Review,Catalog,Proposal,Option,Saved,Decision,Reasoned,Stats} from '../types/workflow.ts'

const flow=(id:string)=>'/workflows/'+encodeURIComponent(id)
const space=(id:string)=>'/workspaces/'+encodeURIComponent(id)
const file=(id:string,name:string)=>space(id)+'/documents/'+encodeURIComponent(name)
export const backend={
  preferences:()=>api<Record<Agent,Preferences>>('/preferences'),
  save:(agent:Agent,settings:Preferences)=>api<Preferences>('/preferences/'+agent,'PUT',settings),
  createSpace:()=>api<{workspace_id:string}>('/workspaces','POST'),
  index:(id:string,revision:number)=>api<{indexed:number;error:string|null;requests:number}>(
    space(id)+'/embeddings','POST',{revision,approve_document_transfer:true}),
  stats:(id:string)=>api<Stats>(space(id)),
  upload:(id:string,doc:File)=>api<{index_hit:boolean;chunks_indexed:number}>(file(id,doc.name),'PUT',doc),
  remove:(id:string,name:string)=>api<void>(file(id,name),'DELETE'),
  plan:(id:string)=>api<Proposal>('/cases/'+encodeURIComponent(id)+'/plan'),
  start:(c:CaseView,workspace:string)=>{
    if(c.status!=='approved')throw new Error('Approve the case brief first.')
    return api<Workflow & {proposal:Proposal}>('/workflows'+(workspace?'?workspace_id='+encodeURIComponent(workspace):''),
      'POST',{case_id:c.case_id,version:c.version})
  },
  approvePlan:(w:Workflow,rejected:string[]=[])=>{
    const tasks=w.tasks.filter(t=>(t.status==='proposed'||t.status==='approved')&&!rejected.includes(t.task_id))
    return api<Workflow>(flow(w.workflow_id)+'/review','POST',{
      action:'approve_plan',version:w.version,...(rejected.length?{reject_ids:rejected}:{}),task_ids:tasks.map(t=>t.task_id),
      search_ids:tasks.filter(t=>t.research).map(t=>t.task_id),
      embedding_ids:tasks.filter(t=>t.document?.hybrid).map(t=>t.task_id),
    })
  },
  workflow:(id:string)=>api<Workflow>(flow(id)),
  refreshInsights:(w:Workflow,task_id:string)=>api<Workflow>(flow(w.workflow_id)+'/review','POST',
    {action:'refresh_insights',version:w.version,task_id}),
  rebuild:(w:Workflow)=>api<Workflow>(flow(w.workflow_id)+'/review','POST',{action:'rebuild',version:w.version}),
  review:(w:Workflow,task_id:string,change:Review)=>api<Workflow>(flow(w.workflow_id)+'/review','POST',
    {...change,task_id,version:w.version}),
  evidence:(id:string)=>api<Catalog>(flow(id)+'/evidence'),
  decisions:(id:string)=>api<Saved[]>(flow(id)+'/decisions'),
  compare:(w:Workflow,options:Option[],simulation=false)=>api<Decision>(flow(w.workflow_id)+'/brief','POST',{version:w.version,options,...(simulation?{case_simulation:true}:{})}),
  reason:(w:Workflow,tasks:string[],feedback:boolean,simulation=false)=>{
    if(tasks.length>3 || (!feedback && needsTransfer(w)))throw new Error('Check selected tasks and feedback consent.')
    return api<Reasoned>(flow(w.workflow_id)+'/reason','POST',{version:w.version,approve_evidence_synthesis:true,allow_evidence_summary:true,
      specialist_tasks:tasks,allow_feedback_transfer:feedback,...(simulation?{case_simulation:true}:{})})
  },
}
export function needsTransfer(w:Workflow){
  return w.tasks.some(t=>t.insights && t.approved && t.status==='completed')
}
export function finalReview(w:Workflow,change:Review){
  if(change.action==='revise')return false
  return w.tasks.filter(t=>w.status==='awaiting_review'?t.status==='proposed':t.verification==='pending').length===1
}
