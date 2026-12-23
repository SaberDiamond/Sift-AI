import type {Activity,CaseView} from '../../types/cases'
import type {Workflow} from '../../types/workflow'

export function caseSpace(c:CaseView){
  return c.attachment_workspace??c.company?.workspace_id??''
}

// Task references point backwards. Exclude an unsupported branch as a unit.
export function scope(w:Workflow){
  const kept=new Set<string>()
  const excluded=[]
  for(const t of w.tasks){
    if(t.status==='rejected')continue
    if(t.status==='proposed'&&(t.capability==='review_only'||t.dependencies.some(id=>!kept.has(id))))excluded.push(t)
    else kept.add(t.task_id)
  }
  return {included:w.tasks.filter(t=>kept.has(t.task_id)),excluded}
}

export function progress(w:Workflow,activity:Activity){
  const latest=new Map<string,string>()
  if(activity.workflow_id===w.workflow_id && activity.pending.some(p=>p.stage==='review'&&p.status==='pending')){
    for(const e of activity.events){
      if(e.stage==='execution'&&e.task_id&&e.version===w.version+1&&e.outcome)latest.set(e.task_id,e.outcome)
    }
  }
  return w.tasks.map(t=>{
    const event=latest.get(t.task_id)
    const status=event==='started'?'running':event??(t.verification==='pending'?'needs confirmation':
      t.verification==='declined'?'figure declined':t.status==='approved'&&w.status==='awaiting_verification'?'waiting for inputs':t.status)
    return {task:t,status}
  })
}
