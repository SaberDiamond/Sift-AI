import {useState} from 'react'
import {needsTransfer} from '../../api/workflow'
import {human,type Catalog,type Workflow,type Option,type Saved} from '../../types/workflow'
import {Badge,Button,Card,Dialog} from '../ui'
import {Lines,Confirm} from '../ui/Actions'

function References({ids,open}:{ids:string[];open:(key:string)=>void}){
  return <div className="actions">{ids.map(id=><button key={id} className="link" onClick={()=>open(id)}>{id}</button>)}</div>
}
function EvidenceItem({id,pool,open}:{id:string;pool:Catalog;open:(key:string)=>void}){
  const item=pool.evidence[id]
  if(!item)return <p>This reference is not available in the saved evidence.</p>
  return <div className="item">
    <div className="actions"><strong>{id}</strong><Badge>{human(item.kind)}</Badge>
      {item.conflict && <Badge tone="amber">Conflicting signals</Badge>}
      <small>{pool.scenario_support ? pool.scenario_support.includes(id)?'Scenario support only':'Context only' : item.qualified?'Eligible for scoring':'Context only'}</small></div>
    <p>{item.detail}</p>
    {item.inputs?.some(s=>s.startsWith('assumed ')) && <div className="notice">This calculation uses assumed inputs. Verify them before acting.</div>}
    {item.sources.map((s,i)=>{
      if(Object.hasOwn(pool.evidence,s))return <button className="link mr-2" key={i} onClick={()=>open(s)}>{s}</button>
      const [name,url,date]=s.split(' | ')
      return <small key={i}>{item.kind==='unverified_search' && url?.startsWith('https://')?
        <><a href={url} rel="noreferrer" target="_blank" className="link">{name} ↗</a> · {date}</>:s}</small>
    })}
    <Lines title="Complementary sources" items={item.complementary_sources??[]}/>
  </div>
}
function useSource(pool:Catalog){
  const [key,set]=useState('')
  return {open:set,dialog:key && <Dialog title="Evidence reference" close={()=>set('')}>
    <EvidenceItem id={key} pool={pool} open={set}/></Dialog>}
}
export function Evidence({pool,w,locked,refresh}:{pool:Catalog;w:Workflow;locked:boolean;refresh:(id:string)=>void}){
  const older=w.tasks.filter(t=>{
    const source=w.tasks.find(d=>d.task_id===t.insights?.document_task)
    return t.insights && t.approved && t.status==='completed' && !t.result?.source_filter &&
      source?.approved && source.status==='completed' && source.document?.customer_evidence &&
      !source.document.hybrid && !source.document.metric && !source.document.cost_feature &&
      !w.tasks.some(x=>x!==t && x.dependencies.includes(source.task_id))
  })
  const {open,dialog}=useSource(pool)
  return <Card className="panel"><h2>Evidence catalog</h2>
    <p>Retrieved passages and direct feedback can support decisions. Public search snippets remain unverified. Only explicitly checked measurements are marked as verified.</p>
    {older.map(t=><div className="notice" key={t.task_id}>
      <p>{t.title} used an earlier feedback filter.</p>
      <Confirm label="Refresh customer evidence locally" title="Refresh customer findings?" disabled={locked} run={()=>refresh(t.task_id)}>
        <p>Repeat only local retrieval {t.insights?.document_task} and classification {t.task_id} using the same index.
          No external requests or financial reruns. The previous checkpoint stays saved.
          Earlier decisions will be marked stale.</p>
      </Confirm>
    </div>)}
    <Lines title="Evidence gaps" items={pool.gaps}/>
    {!Object.keys(pool.evidence).length && <p>No eligible outputs recorded.</p>}
    {Object.keys(pool.evidence).map(id=><EvidenceItem key={id} id={id} pool={pool} open={open}/>)}
    {dialog}</Card>
}

export function SavedBrief({record}:{record:Saved}){
  const result=record.result!
  const brief='brief' in result?result.brief:result
  const strategy='brief' in result?result.strategy:null
  const fallback='brief' in result && result.fallback
  const failure='brief' in result ? result.events?.at(-1) : undefined
  const {open,dialog}=useSource(brief)
  return <Card className="panel">
    {brief.scenario_support && <p className="notice">Case simulation · Conditional on the supplied packet.
      Customer testimony is illustrative. These results do not validate real-world demand or returns.</p>}
    <Badge tone={brief.outcome==='recommended'?'green':'amber'}>{human(brief.outcome)}</Badge>
    <h2 className="mt-4">{brief.primary_objective}</h2><p>{brief.consultant_summary}</p>
    {fallback?<div className="notice" role="status">
      <strong>Inconclusive · Local evidence summary</strong>
      <p>{failure?.outcome==='provider_error'
        ? (failure.provider_http_status===503?'Gemini was temporarily unavailable (503).':'Gemini could not complete synthesis.')
        :'The Consultant response failed validation.'} No automatic retry was made.</p>
      <p>Only reviewed evidence and checked calculations are shown. No option was selected.</p>
    </div>:<small>Impact and feasibility are {strategy?'model':'reviewer'} estimates. The reviewer makes the final decision.</small>}
    {(['recommendations','alternatives'] as const).map(group=>brief[group].map(({option:o,...a})=>{
      const candidate=strategy?.options.find(item=>item.option_id===o.option_id)
      return <div key={o.option_id} className="item">
        <div className="actions"><h3>{o.title}</h3><Badge>{group==='alternatives'?'Alternative · ':''}{human(a.outcome)}</Badge></div>
        {candidate && <p>{candidate.rationale}</p>}
        {o.support.map(id=>{
          const item=brief.evidence[id]
          if (!brief.scenario_support?.includes(id) || item?.kind!=='simulation' || !item.financial_summary) return null
          return <div key={id} className="notice">{item.financial_summary}
            <References ids={item.sources} open={open}/></div>
        })}
        <small>{a.score!=null?'Score '+a.score+' · ':''}{a.reason}</small>
        <dl><dt>Trade-off</dt><dd>{o.trade_off}</dd>
          {candidate && <><dt>Risk</dt><dd>{candidate.risk}</dd></>}
          <dt>Supporting evidence</dt><dd>{o.support.length?<References ids={o.support} open={open}/>:'None cited'}</dd>
          <dt>Counterevidence</dt><dd>{o.counterevidence.length?<References ids={o.counterevidence} open={open}/>:'None cited'}</dd></dl>
      </div>}))}
    {Object.entries(brief.evidence).filter(([id,item])=>fallback
      ? (brief.scenario_support?.includes(id)??item.qualified)
      : item.kind==='calculation'||item.inputs?.length).map(([id,item])=>
      <details className="item" key={id}>
        <summary>{item.financial_summary??(item.kind==='simulation'?'Simulated result':human(item.kind))+' · '+id}</summary>
        <EvidenceItem id={id} pool={brief} open={open}/>
      </details>)}
    {strategy && <><h3>Uncertainty</h3><p>{strategy.uncertainty}</p><h3>Assumption challenge</h3><p>{strategy.assumption_challenge}</p>
      {strategy.deferred?.map(d=><div key={d.evidence_id}><References ids={[d.evidence_id]} open={open}/>{d.reason}</div>)}</>}
    {'brief' in result && Object.entries(result.interpretations).map(([task,review])=>{
      const refs=(ids:string[])=>ids.map(id=>result.feedback_references[task]?.[id]??id).join(', ')
      return <details key={task}><summary>{task} · Specialist interpretation</summary>
        {review.assessments?.map(a=><div key={a.source_id} className="item">
          <References ids={[a.source_id]} open={open}/><small>Relevance · {a.relevance} · Credibility · {a.credibility}</small>
          <p>{a.rationale}</p><p>{a.implication}</p></div>)}
        {review.contradictions?.map((r,i)=><div key={i}><p>{r.tension}</p><References ids={r.sources} open={open}/></div>)}
        {review.themes?.map((theme,i)=><div key={i} className="item"><h3>{theme.need}</h3>
          <p>Hypothesis · {theme.opportunity_hypothesis}</p>
          <small>Supporting · {refs(theme.supporting)}</small>
          {!!theme.opposing.length && <small>Opposing · {refs(theme.opposing)}</small>}
          {!!theme.complementary.length && <small>Complementary · {refs(theme.complementary)}</small>}</div>)}
      </details>
    })}
    <Lines title="Assumptions" items={brief.assumptions}/><Lines title="Risks" items={brief.risks}/>
    <Lines title="Missing evidence" items={brief.gaps}/><Lines title="Next investigations" items={brief.investigations}/>
    <details><summary>Scoring and evidence snapshot</summary><p>{brief.scoring}</p>
      <References ids={Object.keys(brief.evidence)} open={open}/></details>
    {dialog}
  </Card>
}

const blank=():Option=>({option_id:crypto.randomUUID(),title:'',impact_estimate:3,feasibility_estimate:3,support:[],counterevidence:[],trade_off:''})
function Compare({pool,send,close,simulation}:{pool:Catalog;simulation:boolean;send:(o:Option[])=>void;close:()=>void}){
  const [items,set]=useState(()=>[blank()])
  return <Dialog title="Compare locally" close={close}>
    <form className="stack" onSubmit={e=>{e.preventDefault();send(items);close()}}>
      {simulation && <strong>Case simulation · cite only confirmed packet inputs and their calculations as support.</strong>}
      <small>Score up to five options with your own estimates. No data leaves the backend.</small>
      {items.map((o,i)=>{
        const update=(patch:Partial<Option>)=>set(items.map(x=>x===o?{...o,...patch}:x))
        return <fieldset className="stack item" key={o.option_id}>
          <label>Option {i+1}<input required maxLength={120} value={o.title} onChange={e=>update({title:e.target.value})}/></label>
          <label>Trade-off<textarea required maxLength={1000} value={o.trade_off} onChange={e=>update({trade_off:e.target.value})}/></label>
          {(['impact_estimate','feasibility_estimate'] as const).map(k=><label key={k}>{human(k)} (1–5)
            <input type="number" required min={1} max={5} value={o[k]} onChange={e=>update({[k]:Number(e.target.value)})}/></label>)}
          {Object.entries(pool.evidence).map(([id,v])=><label key={id}>{id} · {v.detail}
            <select onChange={e=>update({
              support:[...o.support.filter(k=>k!==id),...(e.target.value==='support'?[id]:[])],
              counterevidence:[...o.counterevidence.filter(k=>k!==id),...(e.target.value==='counter'?[id]:[])]
            })}><option value="">Unused</option><option value="support" disabled={o.support.length>=12}>Support</option>
              <option value="counter" disabled={o.counterevidence.length>=12}>Counterevidence</option></select></label>)}
          {items.length>1 && <button type="button" className="link" onClick={()=>set(items.filter(x=>x!==o))}>Remove option</button>}
        </fieldset>})}
      <Button className="secondary" disabled={items.length>=5} onClick={()=>set([...items,blank()])}>Add option</Button>
      <Button type="submit">Save local comparison</Button>
    </form>
  </Dialog>
}

interface Props {
  pool:Catalog; w:Workflow; history:Saved[]; locked:boolean
  compare:(options:Option[],simulation:boolean)=>void; reason:(ids:string[],feedback:boolean,simulation:boolean)=>void
}
export function Decisions({pool,w,history,locked,compare,reason}:Props){
  const [selected,set]=useState('')
  const [simulation,setSimulation]=useState(false)
  const packetCosts=w.tasks.some(t=>t.comparison?.length || (t.build && t.simulated && t.verification==='human_verified'))
  const [local,edit]=useState(false)
  const [tasks,pick]=useState<string[]>([])
  const [feedback,consent]=useState(false)
  const current=history.find(d=>d.decision_id===selected)??history[0]
  const eligible=w.tasks.filter(t=>t.status==='completed' && t.approved && ((t.insights && (t.insights.records.some(r=>['direct','note'].includes(r.origin)) ||
    Object.values(pool.evidence).some(e=>e.task_id===t.insights?.document_task && e.kind==='document'))) ||
    t.research && Object.values(pool.evidence).some(e=>e.task_id===t.task_id && e.kind==='unverified_search')))
  const transfer=needsTransfer(w)
  return <div className="stack">
    <Card className="panel"><h2>Decision brief</h2>
      {Object.values(pool.evidence).some(e=>e.kind==='simulation') && <p className="notice">Simulated evidence is exploratory. It cannot verify demand or financial outcomes.</p>}
      {packetCosts && <label className="item block"><input type="checkbox" checked={simulation}
        disabled={locked} onChange={e=>setSimulation(e.target.checked)}/> Case simulation · I confirm the reviewed
        financial figures are supplied case inputs. Use them and their calculations for conditional comparisons only.</label>}
      <p>Compare your options locally or authorize the Consultant to propose options from eligible evidence.</p>
      <div className="actions">
        <Button className="secondary" disabled={locked} onClick={()=>edit(true)}>Compare locally</Button>
        <Confirm label="Consultant synthesis" disabled={locked} title="Authorize evidence synthesis?" accept="Authorize synthesis" prevent={transfer&&!feedback} onCancel={()=>{consent(false);pick([])}}
          run={()=>{reason(tasks,feedback,simulation);setSimulation(false);consent(false);pick([])}} >
          {simulation && <strong>Case simulation · conditional comparisons only</strong>}
          <p>Google Gemini may receive planning context, any company background, preferences, the evidence catalog including document passages, and selected interpretations. Up to {1+tasks.length} {tasks.length?'generations':'generation'} can consume quota. Saved results may be reused. If Consultant synthesis fails, a local evidence summary will be saved without a recommendation or another call.</p>
          {eligible.length>0 && <h3>Optional specialist interpretation · up to three</h3>}
          {eligible.map(t=><label className="item block" key={t.task_id}>
            <input type="checkbox" checked={tasks.includes(t.task_id)} disabled={!tasks.includes(t.task_id)&&tasks.length===3}
              onChange={e=>pick(e.target.checked?[...tasks,t.task_id]:tasks.filter(id=>id!==t.task_id))}/>{t.title}</label>)}
          {transfer && <label className="notice block"><input type="checkbox" checked={feedback} onChange={e=>consent(e.target.checked)}/>
            I authorize transfer of feedback context and selected customer records or passages to Gemini.</label>}
        </Confirm>
      </div>
      {local && <Compare pool={pool} simulation={simulation} send={options=>{compare(options,simulation);setSimulation(false)}} close={()=>edit(false)}/>}
    </Card>
    {current?<><label>Saved decisions<select value={current.decision_id} onChange={e=>set(e.target.value)}>
      {history.map(d=><option key={d.decision_id} value={d.decision_id}>{new Date(d.created_at).toLocaleString()} · {d.result&&'brief' in d.result&&d.result.fallback?'Local fallback':d.kind} {d.stale?'· stale':''}</option>)}</select></label>
      {current.stale||!current.result?<div className="notice">The evidence has changed. This decision is no longer current.</div>:
        <SavedBrief key={current.decision_id} record={current}/>}</>:<small>No saved decision briefs.</small>}
  </div>
}
