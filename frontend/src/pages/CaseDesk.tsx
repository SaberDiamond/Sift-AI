import {useEffect,useState} from 'react'
import {Link,useSearchParams} from 'react-router-dom'
import {backend} from '../api/workflow'
import {cases} from '../api/cases'
import {useCases} from '../context/Cases'
import {useResource} from '../hooks/useResource'
import {Badge,Button,Card,Loading,Problem} from '../components/ui'
import {useCommand} from '../components/ui/Actions'
import {Snapshot} from '../components/cases/Company'
import {Investigation} from '../components/consultant/Investigation'
import {caseSpace} from '../components/consultant/progress'
import {Conversation} from '../components/consultant/Conversation'
import {BriefPanel} from '../components/cases/Brief'
import {ActivityView} from '../components/workflow/Findings'
import {RequestPlan,Plan} from '../components/workflow/Plan'
import {Evidence,Decisions} from '../components/workflow/Decisions'
import {human} from '../types/workflow'
import type {CaseView,Activity} from '../types/cases'

const tabs={consultant:'Consultant',overview:'Overview',plan:'Investigation plan',activity:'Agent activity',evidence:'Evidence',decisions:'Decision brief'}

async function loadFlow(key:string){
  const [caseId,id]=key.split('/')
  if(!id)return null
  const [w,proposal]=await Promise.all([backend.workflow(id),backend.plan(caseId)])
  if(w.case_id!==caseId)throw new Error('Workflow and case do not match.')
  if(w.status!=='finished')return {w,proposal}
  const [pool,history]=await Promise.all([backend.evidence(id),backend.decisions(id)])
  return {w,proposal,pool,history}
}
interface Events {data?:Activity;error?:Error;reload:()=>void}
export function CaseDesk({c,events,initialError}:{c:CaseView;events:Events;initialError?:Error}){
  const [planningError,clearPlanningError]=useState(initialError)
  const [params]=useSearchParams()
  const view=params.get('view')??''
  const tab=Object.hasOwn(tabs,view)?view:'consultant'
  const {reload,active}=useCases()
  const cmd=useCommand()
  const [live,set]=useState<Activity>()
  const activity=live??events.data
  const id=activity?.workflow_id
  const flow=useResource(c.case_id+'/'+(id??''),loadFlow)
  const w=flow.data?.w
  const pending=activity?.pending??[]
  const polling=cmd.busy||pending.some(p=>p.status==='pending')
  const locked=!!planningError||cmd.busy||!!cmd.error||!activity||!!pending.length||w?.status==='interrupted'
  function refresh(){
    clearPlanningError(undefined);cmd.clear();set(undefined);reload();events.reload();flow.reload()
  }
  useEffect(()=>{
    if(!polling)return
    let disposed=false
    let timer:number
    const poll=async()=>{
      try{
        const next=await cases.activity(c.case_id)
        if(disposed)return
        if(!cmd.busy && !next.pending.length){refresh();return}
        set(next)
        timer=window.setTimeout(poll,1300)
      }catch{if(!disposed)timer=window.setTimeout(poll,3500)}
    }
    timer=window.setTimeout(poll,750)
    return ()=>{disposed=true;clearTimeout(timer)}
  },[polling,c.case_id,cmd.busy])
  function change(label:string,action:()=>Promise<unknown>){
    if(locked)return
    void cmd.run(label,async()=>{
      try{await action()}
      finally{set(undefined);events.reload();reload();flow.reload()}
    })
  }
  return <div className="stack">
    <div className="actions justify-between">
      <div className="min-w-0 flex-1"><Badge tone="green">Brief approved</Badge>{c.company && <Badge>{c.company.name} · v{c.company.version}</Badge>}
        <h1 className="case-title">{c.brief.problem}</h1></div>
      <Button className="secondary" disabled={cmd.busy} onClick={refresh}>Refresh</Button>
    </div>
    <div className="tabs" aria-label="Case views">
      {Object.entries(tabs).map(([key,title])=><Link key={key} aria-current={tab===key?'page':undefined} to={'?view='+key}>{title}</Link>)}
    </div>
    {planningError && <><small>Your brief was approved. Check saved progress before requesting another plan.</small><Problem error={planningError} retry={refresh}/></>}
    {cmd.error && <Problem error={cmd.error} retry={refresh}/>}
    {events.error && <Problem error={events.error} retry={refresh}/>}
    {flow.error && <Problem error={flow.error} retry={refresh}/>}
    {tab!=='activity' && pending.map((p,i)=><div key={i} className="notice">{human(p.stage)} · {p.status}. {p.status==='interrupted'?'Check recorded activity before taking further action. No automatic replay.':''}</div>)}
    {w?.status==='interrupted' && <div className="notice">Workflow interrupted. Review recorded activity before continuing.</div>}
    {tab==='overview' && <>
      <Card className="panel"><h2>{c.brief.primary_objective}</h2>
        <p>{w?'Investigation · '+human(w.status):flow.error?'Workflow unavailable':'Review your brief and choose the next investigation.'}</p>
        {!flow.error && <Link className="link" to={w?.status==='finished'?'?view=decisions':'?view=plan'}>
          {w?.status==='finished'?'Open decisions →':w?'Review tasks →':'Plan investigation →'}</Link>}
      </Card>
      {c.company && <Snapshot company={c.company}/>}
      <BriefPanel c={c} locked save={()=>{}} approve={()=>{}}/>
    </>}
    {tab==='consultant' && <Conversation c={c}>
      <details className="thread-history"><summary>Approved brief · {c.brief.primary_objective}</summary>
        <BriefPanel c={c} locked save={()=>{}} approve={()=>{}}/>
        {c.company && <Snapshot company={c.company}/>}
      </details>
      {activity && !flow.error && flow.data===null && !polling && <Card className="panel stack">
        <h2>Prepare the investigation</h2>
        <small>The approved brief, preferences and any company background may be sent to Gemini for one planning generation. Saved proposals are reused. No specialist executes yet.</small>
        <Button disabled={locked} onClick={()=>change('Preparing your plan…',()=>backend.start(c,caseSpace(c)))}>
          {active?.has_plan?'Connect saved plan':'Authorize planning'}</Button>
      </Card>}
      {w && flow.data && activity && <Investigation key={w.workflow_id+w.version} w={w} activity={activity}
        proposal={flow.data.proposal} pool={flow.data.pool} history={flow.data.history} locked={locked}
        approve={ids=>change('Running approved investigations…',()=>backend.approvePlan(w,ids))}
        submit={(task,r)=>change('Checking your source and resuming approved work…',()=>backend.review(w,task,r))}
        synthesize={(feedback,scenario)=>change('Preparing your decision brief…',()=>backend.reason(w,[],feedback,scenario))}/>}
    </Conversation>}
    {tab==='activity' && activity && <ActivityView activity={activity} tasks={w?.tasks??[]}/>}
    {!events.error && !flow.error && (!activity || flow.data===undefined) && <Loading>Checking saved progress…</Loading>}
    {tab==='plan' && activity && !flow.error && (flow.data===null?
      <RequestPlan attached={c.attachment_workspace} company={c.company} saved={!!active?.has_plan} locked={locked} start={workspace=>change('Preparing the investigation…',()=>backend.start(c,workspace))}/>:
      w && flow.data && <Plan rebuild={()=>change('Rebuilding local assignments…',()=>backend.rebuild(w))} key={w.version} w={w} proposal={flow.data.proposal} locked={locked}
        approve={()=>change('Running approved investigations…',()=>backend.approvePlan(w))}
        submit={(task,r)=>change('Recording review and checking approved work…',()=>backend.review(w,task,r))}/>)}
    {(tab==='evidence'||tab==='decisions') && !flow.error && activity && flow.data!==undefined &&
      (flow.data?.pool && w?tab==='evidence'?<><small>{w.workspace_id?(c.company&&w.workspace_id===c.company.workspace_id?'Company workspace · '+c.company.name+' · profile v'+c.company.version:'Case workspace')+' · '+w.workspace_id:'No document workspace'}</small>
          <Evidence pool={flow.data.pool} w={w} locked={locked}
            refresh={id=>change('Refreshing local feedback…',()=>backend.refreshInsights(w,id))}/></>:
        <Decisions key={w.workflow_id+w.version} w={w} history={flow.data.history} pool={flow.data.pool} locked={locked}
          compare={(options,simulation)=>change('Comparing options locally…',()=>backend.compare(w,options,simulation))}
          reason={(tasks,allow,simulation)=>change('Preparing the decision brief…',()=>backend.reason(w,tasks,allow,simulation))}/>:
        <Card className="panel"><h2>{tab==='evidence'?'Evidence':'Decision brief'}</h2>
          <p>Complete task reviews and any measurement checks first. Available findings appear in agent activity.</p>
          <Link className="link" to="?view=plan">Go to investigation plan →</Link></Card>)}
  </div>
}
