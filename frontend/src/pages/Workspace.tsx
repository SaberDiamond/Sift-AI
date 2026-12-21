import {useEffect, useRef, useState} from 'react'
import {Link, useNavigate, useParams, useSearchParams} from 'react-router-dom'
import {ArrowUp, Sparkles} from 'lucide-react'
import {cases, submission, RequestError} from '../api/cases'
import {BriefPanel} from '../components/cases/Brief'
import {Badge, Button, Card, Dialog, Loading, Problem} from '../components/ui'
import {useCases} from '../context/Cases'
import {useResource} from '../hooks/useResource'
import {ProfileChoice,Snapshot} from '../components/cases/Company'
import type {Activity, CaseView, Company} from '../types/cases'
import {ActivityView} from '../components/workflow/Findings'
import {CaseDesk} from './CaseDesk'
import {labels} from './Library'

function Composer({start=false,disabled,send,company}:{company?:Company;start?:boolean;disabled:boolean;send:(s:string)=>void}){
  const [text,set]=useState('')
  const [confirm,setConfirm]=useState(false)
  const min=start?20:1
  const valid=text.trim().length>=min && !disabled
  return <form onSubmit={e=>{e.preventDefault();if(valid)setConfirm(true)}}>
    <textarea aria-label={start?'Case description':'Reply to Consultant'} rows={start?7:4}
      maxLength={start?20000:1000} required disabled={disabled} value={text} onChange={e=>set(e.target.value)}
      placeholder={start?'Describe the problem, your goals, constraints and any strategy you’d like the Consultant to use…':'Answer the questions in your own words…'}/>
    <div className="flex flex-wrap justify-between gap-3 items-center mt-3">
      <small>{start && text.trim().length<min?'At least 20 characters · ':''}External AI processing · may use quota</small>
      <Button type="submit" disabled={!valid}>{start?'Start discovery':'Send reply'}<ArrowUp size={16}/></Button>
    </div>
    {confirm && <Dialog close={()=>setConfirm(false)} title="Authorize discovery?">
      {company && <p>Authorize sharing the full saved background of {company.name} (v{company.version}) with Gemini for this case. Documents require separate approvals.</p>}
      <p>Google Gemini will receive your case context, instructions and input. This may consume quota. Exclude sensitive information.</p>
      <div className="actions justify-end"><Button className="secondary" onClick={()=>setConfirm(false)}>Cancel</Button>
        <Button disabled={!valid} onClick={()=>{setConfirm(false);send(text.trim())}}>Authorize and send</Button></div>
    </Dialog>}
  </form>
}

function useAction(){
  const {setBusy,busy,reload}=useCases()
  const [error,set]=useState<Error>()
  const guard=useRef(false)
  const alive=useRef(true)
  useEffect(()=>()=>{alive.current=false},[])
  async function run(label:string,action:()=>Promise<CaseView>,success:(c:CaseView)=>void){
    if(guard.current||busy)return
    guard.current=true
    set(undefined)
    setBusy(label)
    try{
      const c=await action()
      if(alive.current)success(c)
    }catch(e){
      if(alive.current)set(e instanceof RequestError?e:new Error('Could not save the request. Check local browser storage.'))
    }finally{
      guard.current=false
      setBusy('')
      reload()
    }
  }
  return {run,error,busy:!!busy}
}

function Start(){
  const navigate=useNavigate()
  const [company,choose]=useState<Company>()
  const {run,error,busy}=useAction()
  const {select}=useCases()
  useEffect(()=>select(''),[select])
  return <div className="start">
    <span className="tile"><Sparkles/></span>
    <h1>What problem are you solving?</h1>
    <p>Describe your case to the Consultant. You’ll review the brief before planning begins.</p>
    <Card className="panel">
      <ProfileChoice company={company} choose={choose}/>
      <Composer start company={company} disabled={busy} send={text=>run('Preparing your brief…',async()=>{
        const attempt=await submission(text,sessionStorage,company)
        const c=await cases.create(text,attempt.key,company)
        attempt.complete()
        return c
      },c=>navigate('/workspace/'+c.case_id,{replace:true}))}/>
      {error && <Problem error={error}/>}
    </Card>
    <Link className="link" to="/cases">Check saved cases</Link>
  </div>
}

function Timeline({activity}:{activity:Activity}){
  return <details className="mt-6"><summary>Recorded activity ({activity.events.length})</summary>
    {activity.events.map(e=><div key={e.id} className="mt-3 text-sm">
      {e.agent} · {e.stage} · {e.outcome ?? 'Recorded'}
      <small>{new Date(e.created_at).toLocaleString()} {e.duration_ms!=null && ' · '+e.duration_ms+' ms'}</small>
    </div>)}</details>
}

function Review({current,reload}:{current:CaseView;reload:()=>void}){
  const {run,error,busy}=useAction()
  const [history,record]=useState<{questions:string[];reply:string}[]>([])
  const [c,update]=useState(current)
  const [params]=useSearchParams()
  const events=useResource(c.case_id,cases.activity)
  const timeline=events.data
  const pending=timeline?.pending ?? []
  const locked=busy || !timeline || pending.length>0 || !!error
  function done(next:CaseView){update(next);events.reload()}
  if(c.status==='approved') return <CaseDesk c={c} events={events}/>
  if(params.get('view')==='activity') return <div className="stack">
    <Link className="link" to={'/workspace/'+c.case_id}>Return to discovery</Link>
    {events.error?<Problem error={events.error} retry={reload}/>:timeline?<ActivityView activity={timeline} tasks={[]}/>:<Loading>Checking activity…</Loading>}
  </div>
  return <>
    <div className="flex flex-wrap items-center gap-3 mb-6"><h1>Case discovery</h1>
      <Badge>{labels[c.status]}</Badge><small>Version {c.version}</small></div>
    {error && <Problem error={error} retry={reload}/>}
    {pending.length>0 && <div className="notice mb-4">An operation is {pending.some(o=>o.status==='interrupted')?'interrupted':'pending'}. No request was replayed. <button className="link" onClick={reload}>Check status</button></div>}
    {c.company && <Snapshot company={c.company}/>}
    <div className="review-grid">
      <Card className="panel">
        <h2 className="flex items-center gap-3"><span className="tile"><Sparkles size={19}/></span>Consultant</h2>
        {history.map((h,i)=><div key={i}><p>{h.questions.join(' ')}</p><p className="reply">{h.reply}</p></div>)}
        <>
          {!c.questions.length && <p>Your brief is ready for review. Add context here or edit it directly.</p>}
          {c.questions.map(q=><div className="question" key={q.question}><h3>{q.question}</h3>
            <p>If unanswered · {q.fallback}</p></div>)}
          <Composer company={c.company} key={c.version} disabled={locked} send={reply=>run('Updating the brief…',()=>cases.answer(c,reply),next=>{
            record([...history,{questions:c.questions.map(q=>q.question),reply}])
            done(next)
          })}/>
        </>
        {timeline?<Timeline activity={timeline}/>:events.error?<Problem error={events.error} retry={reload}/>:<Loading>Checking activity…</Loading>}
      </Card>
      <BriefPanel key={c.version} c={c} locked={locked}
        save={b=>run('Saving corrections…',()=>cases.edit(c,b),done)}
        approve={(a,n)=>run('Saving approval…',()=>cases.approve(c,a,n),done)}/>
    </div>
  </>
}

function Resume({id}:{id:string}){
  const {select,reload:refresh}=useCases()
  useEffect(()=>select(id),[select,id])
  const {data,error,reload}=useResource(id,cases.open)
  const reset=()=>{refresh();reload()}
  return error?<Problem error={error} retry={reset}/>:data?<Review current={data} reload={reset}/>:<Loading>Opening case…</Loading>
}
export function Workspace(){
  const {id}=useParams()
  return id?<Resume key={id} id={id}/>:<Start/>
}
