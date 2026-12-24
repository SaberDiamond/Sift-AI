import {useState} from 'react'
import {finalReview,needsTransfer} from '../../api/workflow'
import type {Activity} from '../../types/cases'
import {roles,human,type Workflow,type Proposal,type Review,type Catalog,type Saved} from '../../types/workflow'
import {Badge,Button,Card} from '../ui'
import {Lines} from '../ui/Actions'
import {Verify} from '../workflow/Plan'
import {SavedBrief} from '../workflow/Decisions'
import {Findings} from '../workflow/Findings'
import {progress,scope} from './progress'

type Props={
  w:Workflow;proposal:Proposal;activity:Activity;locked:boolean
  approve:(excluded:string[])=>void;submit:(id:string,r:Review)=>void
  pool?:Catalog;history?:Saved[];synthesize:(feedback:boolean,simulation:boolean)=>void
}

function DecisionDelivery({w,pool,history,locked,synthesize}:{w:Workflow;pool:Catalog;history:Saved[];
  locked:boolean;synthesize:Props['synthesize']}){
  const [allow,consent]=useState(false)
  const [scenario,setScenario]=useState(false)
  const current=history.filter(d=>d.kind==='reasoning'&&d.result&&!d.stale)
  const saved=current.find(d=>d.result&&'brief' in d.result&&!d.result.fallback)??current[0]
  const items=Object.values(pool.evidence)
  const transfer=needsTransfer(w)
  const costs=w.tasks.some(t=>t.comparison?.length || (t.build && t.simulated && t.verification==='human_verified'))
  if(saved)return <div className="stack">
    <h2>Decision brief <Badge>Saved</Badge></h2>
    <SavedBrief key={saved.decision_id} record={saved}/>
  </div>
  return <Card className="panel stack">
    <h2>What the investigation found</h2>
    {history.some(d=>d.stale)&&<small>An earlier decision is stale. Only current evidence will be used.</small>}
    <Lines title="Open questions and gaps" items={pool.gaps}/>
    {items.length===0?<p>There’s no eligible evidence to synthesize. Review the missing sources above before starting another investigation.</p>:<>
      <details><summary>Review evidence ({items.length})</summary>
        {items.map((e,i)=><div className="item" key={i}><Badge>{human(e.kind)}</Badge> {e.detail}
          <small>{e.sources.join(' · ')}</small></div>)}
      </details>
      {items.some(e=>e.kind==='simulation')&&<div className="notice">Simulated inputs cannot establish real demand or returns.</div>}
      {costs&&<label><input type="checkbox" disabled={locked} checked={scenario} onChange={e=>setScenario(e.target.checked)}/> Case simulation · These confirmed financial figures are supplied scenario inputs. Use them only for conditional comparisons.</label>}
      <div>I can now compare options and explain where the evidence falls short.</div>
      <small>Google Gemini may receive the planning context, company background, preferences and evidence catalog, including passages. Up to one generation may consume quota. Saved results are reused. If synthesis fails, I’ll save a local evidence summary without a recommendation or another call.</small>
      {transfer&&<label><input type="checkbox" disabled={locked} checked={allow} onChange={e=>consent(e.target.checked)}/> I authorize sharing feedback context and customer passages with Gemini.</label>}
      <Button disabled={locked||(transfer&&!allow)} onClick={()=>synthesize(allow,scenario)}>Authorize synthesis</Button>
    </>}
  </Card>
}

export function Investigation({w,proposal,activity,locked,approve,submit,pool,history,synthesize}:Props){
  const {included,excluded}=scope(w)
  const plan=proposal.plan
  const steps=w.revised_workstreams??plan.workstreams
  const external=included.filter(t=>t.research||t.document?.hybrid)
  const checks=w.tasks.filter(t=>t.verification==='pending')
  const rows=progress(w,activity)
  const running=rows.some(({status})=>status==='running'||status==='waiting')
  const active=[...new Set(rows.filter(row=>row.status==='running').map(row=>roles[row.task.capability][0]))]
  const reviewing=w.status==='awaiting_review'&&!running
  const gaps=rows.filter(({status})=>['failed','skipped','figure declined','rejected'].includes(status))
  const details=<details><summary>Approach, dependencies and evidence needs</summary>
    {w.tasks.map((t,i)=><div className="item" key={t.task_id}><strong>{t.task_id} · {t.title}</strong>
      <p>{steps[i]?.purpose??t.expected_output}</p>
      <small>{roles[t.capability][0]} · {t.dependencies.length?'Requires '+t.dependencies.join(', '):'Independent'}
        {t.calculation?' · '+human(t.calculation.operation):''}</small>
      {t.document&&<small>Document query · {t.document.query}</small>}
    </div>)}
    <Lines title="Evidence needed" items={plan.evidence_needs.map(e=>e.question)}/>
    <Lines title="Assumptions" items={plan.assumptions}/>
    <Lines title="Risks" items={plan.risks.map(r=>r.description)}/>
  </details>
  if(reviewing)return <Card className="panel stack">
    <h2>Proposed investigation</h2>
    <div>{plan.summary}</div>
    {included.map(t=><div key={t.task_id}>
      <Badge>{roles[t.capability][0]}</Badge> <strong>{t.title}</strong>
      <small>{t.expected_output}</small>
      {t.calculation&&<small>{human(t.calculation.operation)} · {t.calculation.inputs.map(x=>typeof x==='number'?'assumed '+x:x.task_id+(x.component==='build'?' build ($)':w.tasks.find(s=>s.task_id===x.task_id)?.document?.cost_feature?' launch ($)':'')).join(', ')}</small>}
    </div>)}
    {!!excluded.length&&<div className="notice">I can’t run these steps. {included.length?'Approving the remaining work declines them.':'The scope needs revision before execution.'}
      {excluded.map(t=><p key={t.task_id}>{t.title} · {t.limitation??'Required evidence is unavailable.'}</p>)}</div>}
    {details}
    {external.length?external.map(t=><div className="notice" key={t.task_id}>{t.research?'Brave Search':'Gemini query embedding'} · up to one request using quota. Authorize sharing this query only if safe.
      <p>{t.research?.query??t.document?.query}</p></div>):<small>Local work only. No external requests during execution.</small>}
    {included.some(t=>t.calculation)&&<small>I’ll pause for any required source figures before calculating.</small>}
    <small>Decision synthesis needs separate permission. Individual changes are optional under Investigation plan → Advanced settings.</small>
    {included.some(t=>t.status==='proposed')&&<Button disabled={locked} onClick={()=>approve(excluded.map(t=>t.task_id))}>
      {excluded.length?'Decline unsupported steps and run the rest':external.length?'Authorize external requests and run':'Approve and run investigation'}</Button>}
  </Card>
  return <>
    <details className="thread-history"><summary>Investigation plan</summary><p>{plan.summary}</p>{details}</details>
    <Card className="panel stack">
      <div aria-live="polite">
        <h2>{running?'Investigation in progress':checks.length?'Source confirmation needed':w.status==='finished'?'Investigation complete':'Check saved progress'}</h2>
        {active.length>0&&<p>Working now · {active.join(' and ')}</p>}
        {!running && checks.length>0&&<p>I need you to check the cited amounts before Data can finish. Declining a figure skips the calculations that depend on it.</p>}
        {rows.map(({task:t,status})=><div key={t.task_id} className="task-line">
          <span><strong>{roles[t.capability][0]}</strong> · {t.title}</span>
          <Badge tone={status==='completed'?'green':'amber'}>{status}</Badge>
        </div>)}
      </div>
      {gaps.map(({task:t,status})=><div key={t.task_id} className="notice">{t.title} · {t.error?human(t.error):status}. This step won’t support a recommendation.</div>)}
      <details><summary>Inspect source passages and calculations</summary>
        {w.tasks.filter(t=>t.approved&&t.status==='completed').map(t=><div className="item" key={t.task_id}>
          <strong>{t.title}</strong><Findings task={t}/></div>)}
      </details>
    </Card>
    {w.status==='awaiting_verification'&&checks.map(t=><Card key={t.task_id} className="panel">
      <Verify task={t} locked={locked} submit={r=>submit(t.task_id,r)} last={finalReview(w,{action:'decline'})}/>
    </Card>)}
    {w.status==='finished'&&pool&&history&&<DecisionDelivery w={w} pool={pool} history={history} locked={locked} synthesize={synthesize}/>}
  </>
}
