import {useState} from 'react'
import {Link} from 'react-router-dom'
import {finalReview} from '../../api/workflow'
import {roles,human,type Task,type Workflow,type Proposal,type Review} from '../../types/workflow'
import {Badge,Button,Card} from '../ui'
import {Confirm,Lines} from '../ui/Actions'
import type {Company} from '../../types/cases'
import {SpacePicker} from '../cases/SpacePicker'
import {Assignment} from './Assignment'
import {Passage,Findings} from './Findings'

export function RequestPlan({locked,start,saved,company}:{company?:Company;locked:boolean;start:(id:string)=>void;saved:boolean}){
  const [id,choose]=useState(company?.workspace_id??'')
  return <Card className="panel stack">
    <h2>{saved?'Connect the saved proposal':'Plan the investigation'}</h2>
    {company?<label><input type="checkbox" checked={!!id} onChange={e=>choose(e.target.checked?company.workspace_id:'')}/>
      Link {company.name} documents · profile v{company.version}
      <small>{company.workspace_id}</small></label>:<SpacePicker id={id} choose={choose} empty="No documents or customer feedback"/>}
    <small>Choose before planning. Document retrieval and feedback require a workspace, even for typed records. This link is permanent for the plan.</small>
    <div className="actions">
      <Confirm label={saved?'Open saved proposal':'Request investigation plan'} title="Create this workflow?" disabled={locked}
        accept={saved?'Use saved plan':'Authorize planning'} run={()=>start(id)}>
        <p>The approved brief, any company background and preferences may be sent to Google Gemini for planning and consume quota. Saved proposals are reused. No specialist will run yet.</p>
        <strong>{id || 'No document workspace selected'}</strong>
      </Confirm>
      <Link className="link" to="/knowledge">Manage workspaces</Link>
    </div>
  </Card>
}
function Verify({task:t,submit,locked,last}:{task:Task;submit:(change:Review)=>void;locked:boolean;last:boolean}){
  const [index,select]=useState(0)
  const [value,set]=useState('')
  const findings=t.result?.findings??[]
  return <div className="stack">
    <h3>Verify {t.document?.metric||t.research?.metric}</h3>
    <label>Source<select value={index} onChange={e=>{select(Number(e.target.value));set('')}}>
      {findings.map((f,i)=><option key={i} value={i}>{i+1} · {f.title||f.document}</option>)}</select></label>
    {findings[index] && <Passage finding={findings[index]}/>}
    <label>Exact number from this source<input value={value} onChange={e=>set(e.target.value.trim())}/></label>
    <small>Check the units and context yourself. {last && 'This final review resumes approved calculations.'}</small>
    <div className="actions">
      <Confirm label="Verify number" title="Confirm this measurement?" disabled={locked||!/^[-]?\d{1,15}(\.\d{1,12})?$/.test(value)}
        run={()=>submit({action:'verify',source_index:index,number:value})}><p>{value} · {t.document?.metric||t.research?.metric} from source {index+1}</p></Confirm>
      <Confirm label="Decline" style="secondary" title="Decline this number?" disabled={locked} run={()=>submit({action:'decline'})}>
        <p>Dependent calculations will be skipped.</p></Confirm>
    </div></div>
}
function ReviewButtons({task:t,w,locked,submit}:{task:Task;w:Workflow;locked:boolean;submit:(a:Review)=>void}){
  const [edit,set]=useState(false)
  const blocked=!t.approved && t.dependencies.some(id=>!w.tasks.find(x=>x.task_id===id)?.approved)
  return <div className="actions mt-4">
    <Button className="secondary" disabled={locked} onClick={()=>set(true)}>{t.capability==='review_only'?'Assign specialist':'Revise'}</Button>
    {edit && <Assignment task={t} w={w} close={()=>set(false)} submit={change=>{set(false);submit(change)}}/>}
    {(['approve','reject'] as const).map(action=>{
      const last=finalReview(w,{action})
      const run=w.tasks.filter(x=>x.approved||action==='approve' && x===t)
      const label=action==='approve'?'Approve':'Reject'
      return <Confirm key={action} label={label} title={label+' '+t.task_id+'?'} accept={last && run.length?label+' and run approved tasks':label}
        style={action==='reject'?'secondary danger':''}
        disabled={locked || action==='approve' && (t.capability==='review_only'||blocked)}
        run={()=>submit({action})}>
        <p>{t.title} · This review cannot be undone.</p>
        {last?<Lines title="Approved work starts immediately" items={run.map(x=>x.task_id+' · '+x.title)}/>:<p>Work starts after the final task review.</p>}
        {(last?run:action==='approve'?[t]:[]).map(x=>x.document?.hybrid && <p className="notice" key={x.task_id}>
          Gemini query embedding · {x.document.query} · up to one external request for this task. Confirm permission to share the query.</p>)}
        {(last?run:action==='approve'?[t]:[]).map(x=>x.research && <p className="notice" key={x.task_id}>
          External Brave Search · {x.research.query} · may consume quota. Confirm the query is public.</p>)}
      </Confirm>
    })}
    {blocked && <small>Approve earlier dependencies first or revise this task.</small>}
  </div>
}
export function Plan({w,proposal,locked,submit}:{w:Workflow;proposal:Proposal;locked:boolean;submit:(id:string,r:Review)=>void}){
  const p=proposal.plan
  return <div className="stack">
    <Card className="panel">
      <h2>Investigation plan</h2><p>{p.summary}</p>
      <Lines title="Objectives" items={p.objectives}/>
      <details><summary>Assumptions, risks and evidence needs</summary>
        <Lines title="Assumptions" items={p.assumptions}/><Lines title="Clarifications" items={p.clarifying_questions}/>
        <Lines title="Risks" items={p.risks.map(r=>r.description+' · '+r.mitigation)}/>
        <Lines title="Evidence" items={p.evidence_needs.map(e=>[e.question,e.suggested_source,e.verification_method].join(' · '))}/>
        <Lines title="Next steps" items={p.next_steps}/></details>
      <small>Workflow v{w.version} · {human(w.status)}</small>
      {w.workspace_id && <Link className="link" to={'/knowledge?id='+w.workspace_id}>Linked document workspace</Link>}
      {w.status==='awaiting_review' && <div className="notice">Assign each proposed workstream or reject it. Saving a revision does not approve it. The final review starts all approved work.</div>}
    </Card>
    {w.tasks.map((t,i)=>{
      const change=(r:Review)=>submit(t.task_id,r)
      const source=t.research||t.document
      return <Card key={t.task_id} className="panel">
        <div className="actions justify-between"><h2>{t.task_id} · {t.title}</h2><Badge>{t.verification==='pending'?'Verify measurement':t.status}</Badge></div>
        <p>{p.workstreams[i].purpose}</p>
        <details><summary>Proposed steps</summary><Lines title="Approach" items={p.workstreams[i].proposed_steps}/></details>
        <dl><dt>{roles[t.capability][0]}</dt><dd>{t.expected_output}</dd>
          <dt>Dependencies</dt><dd>{t.dependencies.join(', ')||'None'}</dd>
          {source && <><dt>{t.research?'Public search':t.document?.hybrid?'Hybrid retrieval requested':'Local keyword retrieval'}</dt><dd>{source.query} · limit {t.research?.source_limit??t.document?.limit} {source.metric && ' · '+source.metric}</dd></>}
          {t.calculation && <><dt>Calculation</dt><dd>{human(t.calculation.operation)} ({t.calculation.inputs.map(v=>typeof v==='number'?v:v.task_id).join(', ')})</dd></>}
          {t.insights && <><dt>Customer input</dt><dd>{t.insights.dataset} · {t.insights.records.length} records · retain unmatched: {t.insights.retain_unmatched?'yes':'no'}</dd></>}
        </dl>
        {t.insights?.records.length?<details><summary>Inspect records</summary>{t.insights.records.map(r=><p key={r.record_id}>{r.record_id} · {r.origin} {r.kind} · {r.text}</p>)}</details>:null}
        {t.status==='proposed' && <ReviewButtons task={t} w={w} locked={locked} submit={change}/>}
        {t.verification==='pending'?<Verify task={t} locked={locked} submit={change} last={finalReview(w,{action:'decline'})}/>:<Findings task={t}/>}
      </Card>
    })}
  </div>
}
