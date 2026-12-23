import {useEffect, useRef, useState} from 'react'
import {Link, useNavigate, useParams, useSearchParams} from 'react-router-dom'
import {ArrowUp, Sparkles} from 'lucide-react'
import {Attachments} from '../components/consultant/Attachments'
import type {Manifest,Transfer} from '../api/cases'
import {cases, RequestError} from '../api/cases'
import {backend} from '../api/workflow'
import {caseSpace} from '../components/consultant/progress'
import {BriefPanel} from '../components/cases/Brief'
import {Badge, Button, Card, Dialog, Loading, Problem} from '../components/ui'
import {useCases} from '../context/Cases'
import {useResource} from '../hooks/useResource'
import {ProfileChoice,Snapshot} from '../components/cases/Company'
import type {Activity, CaseView, Company} from '../types/cases'
import {ActivityView} from '../components/workflow/Findings'
import {Conversation} from '../components/consultant/Conversation'
import {CaseDesk} from './CaseDesk'
import {labels} from './Library'

function Composer({id,version,disabled,send,company,onWorking}:{id:string;version?:number;company?:Company;
  disabled:boolean;send:(s:string,documents?:Transfer)=>void;onWorking?:(busy:boolean)=>void}){
  const start=!version
  const slot='sift:message:'+id
  const [text,set]=useState(()=>sessionStorage.getItem(slot)??'')
  const [files,update]=useState<Manifest|null>(null)
  const [working,work]=useState(true)
  const attached=!!files?.documents.length
  const [confirm,setConfirm]=useState(false)
  const min=start?20:1
  const valid=text.trim().length>=min && !disabled && !working
  return <form onSubmit={e=>{e.preventDefault();if(valid)setConfirm(true)}}>
    <textarea aria-label={start?'Case description':'Reply to Consultant'} rows={start?4:2}
      maxLength={start?20000:1000} required disabled={disabled} value={text} onChange={e=>{set(e.target.value);sessionStorage.setItem(slot,e.target.value)}}
      placeholder={start?'Describe the problem, your goals, constraints and any strategy you’d like the Consultant to use…':'Reply to the Consultant or add context…'}/>
    <Attachments id={id} version={version} disabled={disabled} onChange={(m,busy)=>{update(m);work(busy);onWorking?.(busy)}}/>
    <div className="flex flex-wrap justify-between gap-3 items-center mt-3">
      <small>{start && text.trim().length<min?'At least 20 characters · ':''}External AI processing · may use quota</small>
      <Button type="submit" disabled={!valid}>{start?'Start discovery':'Send reply'}<ArrowUp size={16}/></Button>
    </div>
    {confirm && <Dialog close={()=>setConfirm(false)} title="Authorize discovery?">
      {company && <p>Authorize sharing the full saved background of {company.name} (v{company.version}) with Gemini for this case.</p>}
      <p>Google Gemini will receive your case context, instructions and input. This may consume quota. Exclude sensitive information.</p>
      {attached && <div className="notice">Authorize sending up to three locally selected excerpts with filenames and source references to Gemini. Short documents may fit in full. No embeddings will be generated.
        {files?.documents.map(d=><small key={d.name}>{d.name}</small>)}</div>}
      <div className="actions justify-end"><Button className="secondary" onClick={()=>setConfirm(false)}>Cancel</Button>
        <Button disabled={!valid} onClick={()=>{setConfirm(false);send(text.trim(),attached&&files?{revision:files.revision,approve_excerpts:true}:undefined)}}>Authorize and send</Button></div>
    </Dialog>}
  </form>
}

function useAction(){
  const {setBusy,busy,reload}=useCases()
  const [error,set]=useState<Error>()
  const guard=useRef(false)
  const alive=useRef(true)
  useEffect(()=>{alive.current=true;return ()=>{alive.current=false}},[])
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

function clearDraft(id:string){
  sessionStorage.removeItem('sift:message:'+id)
  sessionStorage.removeItem('sift:failed:'+id)
}

function Start(){
  const [draft]=useState(()=>{
    const id=sessionStorage.getItem('sift:new-draft')||crypto.randomUUID()
    sessionStorage.setItem('sift:new-draft',id)
    return id
  })
  const navigate=useNavigate()
  const [company,choose]=useState<Company>()
  const {run,error,busy}=useAction()
  const {select}=useCases()
  useEffect(()=>select(''),[select])
  return <div className="start">
    <span className="tile"><Sparkles/></span>
    <h1>What problem are you solving?</h1>
    <p>Start a conversation with the Consultant. You’ll review the case brief before planning begins.</p>
    <Card className="panel">
      <ProfileChoice company={company} choose={choose}/>
      <Composer id={draft} company={company} disabled={busy} send={(text,documents)=>run('Preparing your brief…',async()=>{
        const c=await cases.create(text,draft,company,documents)
        clearDraft(draft)
        sessionStorage.removeItem('sift:new-draft')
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
  const [planError,failed]=useState<Error>()
  const [uploading,setUploading]=useState(false)
  const [editing,setEditing]=useState(false)
  const [c,update]=useState(current)
  const [params]=useSearchParams()
  const events=useResource(c.case_id,cases.activity)
  const timeline=events.data
  const pending=timeline?.pending ?? []
  const locked=busy || !timeline || pending.length>0 || !!error
  function done(next:CaseView){setEditing(false);update(next);events.reload()}
  if(c.status==='approved') return <CaseDesk c={c} events={events} initialError={planError}/>
  if(params.get('view')==='activity') return <div className="stack">
    <Link className="link" to={'/workspace/'+c.case_id}>Return to discovery</Link>
    {events.error?<Problem error={events.error} retry={reload}/>:timeline?<ActivityView activity={timeline} tasks={[]}/>:<Loading>Checking activity…</Loading>}
  </div>
  return <>
    <div className="flex flex-wrap items-center gap-3 mb-6"><h1>Consultant</h1>
      <Badge>{labels[c.status]}</Badge><small>Version {c.version}</small></div>
    {error && <Problem error={error} retry={reload}/>}
    {pending.length>0 && <div className="notice mb-4">An operation is {pending.some(o=>o.status==='interrupted')?'interrupted':'pending'}. No request was replayed. <button className="link" onClick={reload}>Check status</button></div>}
    {c.company && <Snapshot company={c.company}/>}
    <Conversation c={c}>
      {!editing && <Card className="panel composer">
        {!c.questions.length && <p>Your draft is ready. Add context here or review it below.</p>}
        <Composer id={c.case_id} version={c.version} onWorking={setUploading} company={c.company} key={c.version} disabled={locked}
          send={(reply,documents)=>run('Updating the brief…',async()=>{
            const next=await cases.answer(c,reply,documents)
            clearDraft(c.case_id)
            return next
          },done)}/>
      </Card>}
      <BriefPanel key={c.version} c={c} locked={locked||uploading} onEditing={setEditing}
        save={b=>run('Saving corrections…',()=>cases.edit(c,b),done)}
        approve={(a,n,plan)=>run(plan?'Approving the brief and preparing your plan…':'Saving approval…',async()=>{
          const approved=await cases.approve(c,a,n)
          clearDraft(c.case_id)
          if(plan){
            try{await backend.start(approved,caseSpace(approved))}
            catch(e){failed(e instanceof RequestError?e:new Error('Check saved planning progress.'))}
          }
          return approved
        },done)}/>
      {timeline?<Timeline activity={timeline}/>:events.error?<Problem error={events.error} retry={reload}/>:<Loading>Checking activity…</Loading>}
    </Conversation>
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
