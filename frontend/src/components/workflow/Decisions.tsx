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
      <small>{item.qualified?'Eligible for scoring':'Context only'}</small></div>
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
export function Evidence({pool}:{pool:Catalog}){
  const {open,dialog}=useSource(pool)
  return <Card className="panel"><h2>Evidence catalog</h2>
    <p>Retrieved passages and direct feedback can support decisions. Public search snippets remain unverified. Only explicitly checked measurements are marked as verified.</p>
    <Lines title="Evidence gaps" items={pool.gaps}/>
    {!Object.keys(pool.evidence).length && <p>No eligible outputs recorded.</p>}
    {Object.keys(pool.evidence).map(id=><EvidenceItem key={id} id={id} pool={pool} open={open}/>)}
    {dialog}</Card>
}

function SavedBrief({record}:{record:Saved}){
  const result=record.result!
  const brief='brief' in result?result.brief:result
  const strategy='brief' in result?result.strategy:null
  const {open,dialog}=useSource(brief)
  return <Card className="panel">
    <Badge tone={brief.outcome==='recommended'?'green':'amber'}>{human(brief.outcome)}</Badge>
    <h2 className="mt-4">{brief.primary_objective}</h2><p>{brief.consultant_summary}</p>
    <small>Impact and feasibility are {strategy?'model':'reviewer'} estimates. The reviewer makes the final decision.</small>
    {(['recommendations','alternatives'] as const).map(group=>brief[group].map(({option:o,...a})=>{
      const candidate=strategy?.options.find(item=>item.option_id===o.option_id)
      return <div key={o.option_id} className="item">
        <div className="actions"><h3>{o.title}</h3><Badge>{group==='alternatives'?'Alternative · ':''}{human(a.outcome)}</Badge></div>
        {candidate && <p>{candidate.rationale}</p>}
        <small>{a.score!=null?'Score '+a.score+' · ':''}{a.reason}</small>
        <dl><dt>Trade-off</dt><dd>{o.trade_off}</dd>
          {candidate && <><dt>Risk</dt><dd>{candidate.risk}</dd></>}
          <dt>Supporting evidence</dt><dd>{o.support.length?<References ids={o.support} open={open}/>:'None cited'}</dd>
          <dt>Counterevidence</dt><dd>{o.counterevidence.length?<References ids={o.counterevidence} open={open}/>:'None cited'}</dd></dl>
      </div>}))}
    {strategy && <><h3>Assumption challenge</h3><p>{strategy.assumption_challenge}</p>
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
function Compare({pool,send,close}:{pool:Catalog;send:(o:Option[])=>void;close:()=>void}){
  const [items,set]=useState(()=>[blank()])
  return <Dialog title="Compare locally" close={close}>
    <form className="stack" onSubmit={e=>{e.preventDefault();send(items);close()}}>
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
  compare:(options:Option[])=>void; reason:(ids:string[],feedback:boolean)=>void
}
export function Decisions({pool,w,history,locked,compare,reason}:Props){
  const [selected,set]=useState('')
  const [local,edit]=useState(false)
  const [tasks,pick]=useState<string[]>([])
  const [feedback,consent]=useState(false)
  const current=history.find(d=>d.decision_id===selected)??history[0]
  const eligible=w.tasks.filter(t=>t.status==='completed' && t.approved && (t.insights ||
    t.research && Object.values(pool.evidence).some(e=>e.task_id===t.task_id && e.kind==='unverified_search')))
  const transfer=needsTransfer(w)
  return <div className="stack">
    <Card className="panel"><h2>Decision brief</h2>
      <p>Compare your options locally or authorize the Consultant to propose options from eligible evidence.</p>
      <div className="actions">
        <Button className="secondary" disabled={locked} onClick={()=>edit(true)}>Compare locally</Button>
        <Confirm label="Consultant synthesis" disabled={locked} title="Authorize evidence synthesis?" accept="Authorize synthesis" prevent={transfer&&!feedback} onCancel={()=>{consent(false);pick([])}}
          run={()=>{reason(tasks,feedback);consent(false);pick([])}} >
          <p>Google Gemini may receive planning context, any company background, preferences, the evidence catalog including document passages, and selected interpretations. Up to {1+tasks.length} {tasks.length?'generations':'generation'} can consume quota. Cached results may be reused.</p>
          {eligible.length>0 && <h3>Optional specialist interpretation · up to three</h3>}
          {eligible.map(t=><label className="item block" key={t.task_id}>
            <input type="checkbox" checked={tasks.includes(t.task_id)} disabled={!tasks.includes(t.task_id)&&tasks.length===3}
              onChange={e=>pick(e.target.checked?[...tasks,t.task_id]:tasks.filter(id=>id!==t.task_id))}/>{t.title}</label>)}
          {transfer && <label className="notice block"><input type="checkbox" checked={feedback} onChange={e=>consent(e.target.checked)}/>
            I authorize transfer of feedback context and selected customer records or passages to Gemini.</label>}
        </Confirm>
      </div>
      {local && <Compare pool={pool} send={compare} close={()=>edit(false)}/>}
    </Card>
    {current?<><label>Saved decisions<select value={current.decision_id} onChange={e=>set(e.target.value)}>
      {history.map(d=><option key={d.decision_id} value={d.decision_id}>{new Date(d.created_at).toLocaleString()} · {d.kind} {d.stale?'· stale':''}</option>)}</select></label>
      {current.stale||!current.result?<div className="notice">The evidence has changed. This decision is no longer current.</div>:
        <SavedBrief key={current.decision_id} record={current}/>}</>:<small>No saved decision briefs.</small>}
  </div>
}
