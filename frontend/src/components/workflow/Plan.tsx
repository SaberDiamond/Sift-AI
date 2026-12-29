import {useState} from 'react'
import {Link} from 'react-router-dom'
import {backend,finalReview} from '../../api/workflow'
import {roles,human,type Task,type Workflow,type Proposal,type Review} from '../../types/workflow'
import {Badge,Button,Card} from '../ui'
import {Confirm,Lines} from '../ui/Actions'
import type {Company} from '../../types/cases'
import {SpacePicker,remembered,slot} from '../cases/SpacePicker'
import {Assignment} from './Assignment'
import {Passage,Findings} from './Findings'

export function RequestPlan({locked,start,saved,company,attached}:{attached?:string;company?:Company;locked:boolean;start:(id:string)=>void;saved:boolean}){
  const [id,choose]=useState(attached??company?.workspace_id??'')
  const [uploading,upload]=useState(false)
  const [notice,report]=useState('')
  async function attach(files:File[]){
    if(!files.length)return
    upload(true)
    report('')
    try{
      const space=(await backend.createSpace()).workspace_id
      localStorage.setItem(slot,JSON.stringify([space,...remembered()]))
      choose(space)
      for(const file of files)await backend.upload(space,file)
      report(files.length+' documents indexed locally. No embeddings requested.')
    }catch{report('Upload incomplete. Check the document workspace before planning.')}
    finally{upload(false)}
  }
  return <Card className="panel stack">
    <h2>{saved?'Connect the saved proposal':'Plan the investigation'}</h2>
    {attached?<p>Case attachments are linked automatically. Shared company files stay separate.</p>:company?<label><input type="checkbox" checked={!!id} onChange={e=>choose(e.target.checked?company.workspace_id:'')}/>
      Link {company.name} documents · profile v{company.version}
      <small>{company.workspace_id}</small></label>:<SpacePicker id={id} choose={choose} empty="No documents or customer feedback"/>}
    {!company && !id && <label>Add documents to a new local workspace (optional)
      <input type="file" multiple accept=".pdf,.md,.txt" disabled={locked||uploading}
        onChange={e=>void attach(Array.from(e.target.files??[]))}/></label>}
    {notice && <p role="status">{notice}</p>}
    <small>{uploading?'Indexing locally…':'Choose carefully. The selected document workspace stays linked to this investigation.'}</small>
    <div className="actions">
      <Confirm label={saved?'Open saved proposal':'Request investigation plan'} title="Create this workflow?" disabled={locked||uploading}
        accept={saved?'Use saved plan':'Authorize planning'} run={()=>start(id)}>
        <p>The approved brief, any company background and preferences may be sent to Google Gemini for planning and consume quota. Saved proposals are reused. No specialist will run yet.</p>
        <strong>{id || 'No document workspace selected'}</strong>
      </Confirm>
      <Link className="link" to="/knowledge">Manage workspaces</Link>
    </div>
  </Card>
}
export function Verify({task:t,submit,locked,last}:{task:Task;submit:(change:Review)=>void;locked:boolean;last:boolean}){
  const [index,select]=useState(0)
  const choices=(i:number)=>t.figure_choices?.[i]??[]
  const feature=t.document?.cost_feature
  const label=feature?feature+(t.build?' launch':' build')+' cost ($)':t.document?.metric||t.research?.metric
  const suggested=(i:number)=>!feature && choices(i).length===1?choices(i)[0]:''
  const [value,set]=useState(suggested(0))
  const findings=t.result?.findings??[]
  const table=t.scenario_table
  if(table){
    const passage=findings[t.source_index??-1]
    return <div className="stack">
      <h3>Check the simulation inputs · {table.reference}</h3>
      <p>{t.scenario_assumptions}</p>
      {passage && <Passage finding={passage}/>}
      {table.rules_index!=null ? <Passage finding={findings[table.rules_index]}/> :
        <small>Check the pilot failure and cost assumptions carefully. No separate payoff rule was matched.</small>}
      {table.rows.map(r=><div className="item" key={r.name}>
        <strong>{r.name}</strong>
        <p>Build ${r.build} · Launch on pass ${r.launch}</p>
        <p>Pilot pass {r.pilot} · Target hit given launch {r.hit}</p>
        <p>Added ARR on hit ${r.hit_arr} · On miss ${r.miss_arr}</p>
      </div>)}
      <small>Check every column and the assumptions. Confirming authorizes the approved calculation once reviews finish.</small>
      <div className="actions">
        <Button disabled={!passage||locked} onClick={()=>submit({action:'confirm_scenario',fingerprint:table.fingerprint})}>Confirm all scenario inputs</Button>
        <Button className="secondary" disabled={locked} onClick={()=>submit({action:'decline'})}>Decline comparison</Button>
      </div>
    </div>
  }
  return <div className="stack">
    <h3>Verify {label}</h3>
    {feature && <small>{t.build?'Build confirmed at $'+t.build.number+' from source '+(1+t.build.source_index)+'. ':''}
      Match the feature and cost column. Confirming a scenario input does not verify actual spending.</small>}
    <label>Source<select value={index} onChange={e=>{select(Number(e.target.value));set(suggested(Number(e.target.value)))}}>
      {findings.map((f,i)=><option key={i} value={i}>{i+1} · {f.title||f.document}{f.page?' · page '+f.page:''}</option>)}</select></label>
    {findings[index] && <Passage finding={findings[index]}/>}
    {choices(index).length>(feature?0:1) && <div className="actions">{choices(index).map(n=>
      <Button key={n} disabled={locked} className="secondary" onClick={()=>set(n)}>{feature?t.amount_labels?.[index]?.[n]+' → $'+n:n}</Button>)}</div>}
    <label>{feature?'Confirm the full dollar amount':'Confirm the cited figure (omit thousands separators)'}<input value={value} onChange={e=>set(e.target.value.trim())}/></label>
    <small>Check the units and context yourself. {last && (!feature||t.build) && 'This final review resumes approved calculations.'}</small>
    <div className="actions">
      <Confirm label="Verify number" title="Confirm this measurement?" disabled={locked||!!feature&&!choices(index).includes(value)||!/^[-]?\d{1,15}(\.\d{1,12})?$/.test(value)}
        run={()=>submit({action:'verify',source_index:index,number:value})}><p>{value} · {label} from source {index+1}</p></Confirm>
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
export function Plan({w,proposal,locked,submit,approve,rebuild}:{rebuild:()=>void;approve:()=>void;w:Workflow;proposal:Proposal;locked:boolean;submit:(id:string,r:Review)=>void}){
  const p={...proposal.plan,workstreams:w.revised_workstreams??proposal.plan.workstreams}
  const canRebuild=w.version===1 && w.tasks.every(t=>t.status==='proposed') && w.tasks.some(t=>t.capability==='review_only')
  const included=w.tasks.filter(t=>t.status==='proposed'||t.status==='approved')
  const blocked=included.some(t=>t.capability==='review_only'||t.dependencies.some(id=>!included.some(x=>x.task_id===id)))
  const external=included.filter(t=>t.research||t.document?.hybrid)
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
      {w.status==='awaiting_review' && <div className="stack mt-4">
        {canRebuild && <Confirm label="Rebuild assignments locally" disabled={locked} title="Update this draft?" run={rebuild}>
          <p>Recompile the saved proposal for review. The original stays saved. No agents run or send external requests.</p>
        </Confirm>}
        <p>{canRebuild?'Try rebuilding the draft before manually adjusting unsupported tasks.':blocked?'Revise or reject unassigned work and unresolved dependencies in Advanced settings.':
          'Review the proposed work below. You can change or decline individual tasks in Advanced settings.'}</p>
        <Confirm label="Review and run investigation" disabled={locked||blocked} title="Approve this investigation?"
          accept="Approve and run" run={approve}>
          <Lines title="Authorized tasks" items={included.map(t=>roles[t.capability][0]+' · '+t.title)}/>
          {external.length===0?<p>Local processing only. No external requests or model calls.</p>:
            <><p>These external requests may consume quota. Confirm that every query is safe to share.</p>
            {external.map(t=><p className="notice" key={t.task_id}>{t.research?'Brave Search':'Gemini query embedding'} · up to one request · {t.research?.query??t.document?.query}</p>)}</>}
          <p>Calculations using retrieved figures pause for confirmation. Gemini synthesis requires separate consent.</p>
        </Confirm>
      </div>}
      {w.status==='finished' && <Link className="link" to="?view=decisions">Review decision brief →</Link>}
      {w.status==='awaiting_verification' && <p>Confirm the highlighted source figures below to finish the calculations.</p>}
    </Card>
    {w.tasks.map((t,i)=>{
      const change=(r:Review)=>submit(t.task_id,r)
      const source=t.research||t.document
      return <Card key={t.task_id} className="panel">
        <div className="actions justify-between"><h2>{t.task_id} · {t.title}</h2><Badge>{t.verification==='pending'?'Verify measurement':t.status}</Badge></div>
        <p>{p.workstreams[i].purpose}</p>
        <p><strong>{roles[t.capability][0]}</strong> · {t.expected_output}</p>
        {t.limitation && <p className="notice">{t.limitation}</p>}
        {t.dependencies.some(id=>w.tasks.some(x=>x.task_id===id&&x.status==='rejected')) && <p className="notice">A required task was declined. Revise or decline this task.</p>}
        {t.calculation && <small>{human(t.calculation.operation)} · {t.calculation.inputs.map(v=>typeof v==='number'?'assumed '+v:v.component==='build'?v.task_id+' build ($)':w.tasks.find(x=>x.task_id===v.task_id)?.document?.cost_feature?v.task_id+' launch ($)':w.tasks.find(x=>x.task_id===v.task_id)?.title??v.task_id).join(' / ')}</small>}
        <details><summary>Advanced settings</summary>
        <details><summary>Proposed steps</summary><Lines title="Approach" items={p.workstreams[i].proposed_steps}/></details>
        <dl><dt>{roles[t.capability][0]}</dt><dd>{t.expected_output}</dd>
          <dt>Dependencies</dt><dd>{t.dependencies.join(', ')||'None'}</dd>
          {source && <><dt>{t.research?'Public search':t.document?.hybrid?'Hybrid retrieval requested':'Local keyword retrieval'}</dt><dd>{source.query} · limit {t.research?.source_limit??t.document?.limit} {source.metric && ' · '+source.metric}</dd></>}
          {t.calculation && <><dt>Calculation</dt><dd>{human(t.calculation.operation)} ({t.calculation.inputs.map(v=>typeof v==='number'?v:v.task_id+(v.component==='build'?'.build':'')).join(', ')})</dd></>}
          {t.insights && <><dt>Customer input</dt><dd>{t.insights.dataset} · {t.insights.records.length} records · retain unmatched: {t.insights.retain_unmatched?'yes':'no'}</dd></>}
        </dl>
        {t.insights?.records.length?<details><summary>Inspect records</summary>{t.insights.records.map(r=><p key={r.record_id}>{r.record_id} · {r.origin} {r.kind} · {r.text}</p>)}</details>:null}
        {t.status==='proposed' && <ReviewButtons task={t} w={w} locked={locked} submit={change}/>}
        </details>
        {t.verification==='pending'?<Verify task={t} locked={locked} submit={change} last={finalReview(w,{action:'decline'})}/>:<Findings task={t}/>}
      </Card>
    })}
  </div>
}
