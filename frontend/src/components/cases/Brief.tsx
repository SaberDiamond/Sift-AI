import {useState} from 'react'
import {Check, Pencil, Plus, X} from 'lucide-react'
import {canApprove, needsAcceptance} from '../../api/cases'
import type {CaseView, Brief, Preferences} from '../../types/cases'
import {Button, Card} from '../ui'

const fields = {
  problem:'Problem', primary_objective:'Primary objective', secondary_objectives:'Secondary objectives',
  constraints:'Constraints', success_criteria:'Success criteria', available_evidence:'Reported evidence',
  missing_evidence:'Missing evidence', assumptions:'Assumptions',
}
const limits = {secondary_objectives:8,constraints:20,success_criteria:8,available_evidence:12,missing_evidence:12,assumptions:15}
const strategies = {methodology:100,response_style:100,strategic_priority:200,instructions:600}
const entries = <T extends object>(obj:T)=>Object.entries(obj) as [keyof T,T[keyof T]][]
const human = (s:string)=>s.replaceAll('_',' ')

function Editor({c,close,save,locked}:{c:CaseView;locked:boolean;close:()=>void;save:(b:Brief)=>void}){
  const [b,set]=useState(()=>structuredClone(c.brief))
  const invalid = entries(fields).some(([key])=>[b[key]].flat().some(s=>!s.trim()))
  return <Card className="panel">
    <h2>Edit case brief</h2>
    <form className="grid gap-5" onSubmit={e=>{e.preventDefault();if(!invalid)save(b)}}>
      {c.questions.length>0 && <p className="notice">Saving replaces the draft and clears unanswered questions. Include any assumptions you want to keep.</p>}
      {entries(fields).map(([key,label])=>{
        const value=b[key]
        if(typeof value==='string') return <label key={key}>{label}
          <textarea required maxLength={1000} value={value} onChange={e=>set({...b,[key]:e.target.value})}/></label>
        const change=(items:string[])=>set({...b,[key]:items})
        return <fieldset key={key}><legend>{label}</legend>
          {value.map((item,i)=><div className="flex items-center gap-2" key={i}>
            <textarea required maxLength={1000} rows={2} aria-label={label+' '+(i+1)} value={item}
              onChange={e=>change(value.map((s,j)=>j===i?e.target.value:s))}/>
            <button type="button" disabled={key==='success_criteria' && value.length===1}
              aria-label={'Remove '+label+' '+(i+1)} onClick={()=>change(value.filter((_,j)=>j!==i))}><X size={17}/></button>
          </div>)}
          {value.length<limits[key as keyof typeof limits] && <button className="link" type="button" onClick={()=>change([...value,''])}><Plus size={15}/>Add item</button>}
        </fieldset>
      })}
      <details><summary>Case strategy instructions</summary>
        {entries(b.strategy).map(([agent,prefs])=><details key={agent}><summary>{human(agent)}</summary>
          {entries(strategies).map(([key,max])=><label key={key}>{human(key)}
            <textarea maxLength={max} value={prefs[key]??''} onChange={e=>{
              const next:Preferences={...prefs,[key]:e.target.value}
              if(!next[key]?.trim())delete next[key]
              set({...b,strategy:{...b.strategy,[agent]:next}})
            }}/></label>)}</details>)}
      </details>
      <div className="actions">
        <Button type="submit" disabled={invalid||locked}>Save corrections</Button>
        <Button type="button" className="secondary" onClick={close}>Cancel</Button>
      </div>
    </form>
  </Card>
}

interface Props {
  c:CaseView
  onEditing?:(value:boolean)=>void
  locked:boolean
  save:(brief:Brief)=>void
  approve:(assumptions:boolean,numbers:boolean,plan?:boolean)=>void
}
export function BriefPanel({c,locked,save,approve,onEditing}:Props){
  const [edit,editing]=useState(false)
  function toggle(value:boolean){editing(value);onEditing?.(value)}
  const [assumptions,accept]=useState(false)
  const [numbers,review]=useState(false)
  const approved=c.status==='approved'
  if(edit && !approved)return <Editor c={c} locked={locked} close={()=>toggle(false)} save={save}/>
  return <Card className="panel">
    <div className="flex justify-between items-center gap-2">
      <h2>Case brief</h2>
      {!approved && <Button className="secondary" disabled={locked} onClick={()=>toggle(true)}><Pencil size={14}/>Edit</Button>}
    </div>
    <dl>{entries(fields).map(([key,label])=><div key={key}><dt>{label}</dt><dd>
      {typeof c.brief[key]==='string'?c.brief[key]:c.brief[key].join('\n') || 'None listed'}
    </dd></div>)}
    {entries(c.brief.strategy).map(([agent,prefs])=>Object.keys(prefs).length>0 &&
      <div key={agent}><dt>{human(agent)} strategy</dt><dd>{entries(prefs).map(([k,v])=>human(k)+': '+v).join('\n')}</dd></div>)}</dl>
    {c.review_flags.length>0 && <div className="notice">
      <h3>{approved?'Numerical review acknowledged':'Review numerical claims'}</h3>
      <p>Removed figures were withheld. Retained figures are unverified context.</p>
      {c.review_flags.map((flag,i)=><div key={i}>{human(flag.field)} · {human(flag.reason)} · {flag.action}</div>)}
    </div>}
    {approved?<p className="success"><Check size={18}/>Approved brief · read only</p>:
      <div className="grid gap-4 mt-5">
        {needsAcceptance(c) && <label><input type="checkbox" checked={assumptions} onChange={e=>accept(e.target.checked)}/> I accept the listed assumptions and any unanswered question fallbacks.</label>}
        {c.requires_numerical_review && <label><input type="checkbox" checked={numbers} onChange={e=>review(e.target.checked)}/> I reviewed the flagged figures and evidence gaps.</label>}
        <small>Approval locks the brief. Planning shares the approved brief, preferences and any company background with Gemini for up to one generation. No specialist work starts yet.</small>
        <div className="actions">
          <Button disabled={locked || !canApprove(c,assumptions,numbers)} onClick={()=>approve(assumptions,numbers,true)}>Approve and authorize planning</Button>
          <Button className="secondary" disabled={locked || !canApprove(c,assumptions,numbers)} onClick={()=>approve(assumptions,numbers)}>Approve brief only</Button>
        </div>
      </div>}
  </Card>
}
