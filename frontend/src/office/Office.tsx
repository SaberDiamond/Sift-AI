import {Component,lazy,Suspense,useCallback,useEffect,useRef,useState,type ReactNode} from 'react'
import {Link,useNavigate} from 'react-router-dom'
import {ArrowUpRight,Pause,Play,Scan,X} from 'lucide-react'
import {useCases} from '../context/Cases'
import {roles} from '../types/workflow'
import {views,type View,type Shot} from './camera'
import {demo,demoClock} from './demo'
import {story,destination as routeFor,type Story} from './activity'
import {subscribe} from './poll'
import {Details,StoryBar} from './StoryBar'
import {Loading} from '../components/ui'
import {team,type Role} from './team'
import './office.css'

const Scene=lazy(()=>import('./Scene'))
class SceneBoundary extends Component<{children:ReactNode;fail:()=>void}>{
  state={error:false}
  static getDerivedStateFromError(){return {error:true}}
  componentDidCatch(){this.props.fail()}
  render(){return this.state.error?null:this.props.children}
}

export function Office(){
  const {active}=useCases()
  const navigate=useNavigate()
  const [selected,select]=useState<Role>()
  const [target,hover]=useState<Role|'meeting'|null>(null)
  const [failed,setFailed]=useState(()=>typeof WebGL2RenderingContext==='undefined')
  const unavailable=useCallback(()=>{setFailed(true);hover(null)},[])
  const [visible,show]=useState(false)
  const [paused,pause]=useState(false)
  const [reduced,reduce]=useState(()=>matchMedia('(prefers-reduced-motion: reduce)').matches)
  const viewport=useRef<HTMLDivElement>(null)
  const [index,setIndex]=useState(-1)
  const [playing,play]=useState(false)
  const [follow,track]=useState(false)
  const [clock]=useState(demoClock)
  const [ended,end]=useState(false)
  const [run,restart]=useState(0)
  const [snapshot,save]=useState<Story>()
  const demoMode=index>=0
  const caseId=active?.case_id
  const state=demoMode?demo[index]:!caseId?story():snapshot?.key===caseId?snapshot:story(caseId,'Checking activity…')
  const start=(n:number)=>{
    end(false);restart(r=>r+1);setIndex(n);play(n>=0);pause(false);select(undefined);setCustom(false)
    setRequest({name:'overview'});setHint(false);save(undefined)
  }
  useEffect(()=>{
    if(!caseId||demoMode||!visible)return
    return subscribe(caseId,save)
  },[caseId,demoMode,visible])
  useEffect(()=>{
    if(!playing||!demoMode||!visible||paused)return
    return clock(index,run,()=>{
      if(index===demo.length-1){end(true);play(false)}
      else setIndex(index+1)
    })
  },[index,playing,demoMode,visible,paused,run,clock])
  const destination=active?'/workspace/'+active.case_id:'/cases'
  const meeting=active?'Open current case':'Choose a case'
  const [request,setRequest]=useState<{name:Shot}>({name:'overview'})
  const [custom,setCustom]=useState(false)
  const [hint,setHint]=useState(true)
  const closeButton=useRef<HTMLButtonElement>(null)
  const selectors=useRef<Partial<Record<Role,HTMLButtonElement>>>({})
  const manual=useCallback(()=>{track(false);setCustom(true);setHint(false);hover(null)},[])
  const showShot=useCallback((name:Shot)=>{
    track(false);setRequest({name});setCustom(false);hover(null);setHint(false)
    select(name in views?undefined:name as Role)
  },[])
  const cue=state.ready?'meeting':team.find(m=>state.cast[m.id]==='Working')?'stations':
    ['Briefing','Synthesizing','Attentive'].includes(state.cast.consultant)?'meeting':'overview'
  useEffect(()=>{
    if(follow&&visible&&!reduced&&!selected&&!paused&&!failed){
      setRequest({name:cue});setCustom(false)
    }
  },[cue,follow,visible,reduced,selected,paused,failed,run])
  const close=useCallback(()=>{
    if(selected)selectors.current[selected]?.focus({preventScroll:true})
    showShot('overview')
  },[selected,showShot])
  useEffect(()=>{
    if(!selected)return
    const el=viewport.current
    if(el && el.getBoundingClientRect().top<65){
      el.scrollIntoView({block:'start',behavior:reduced?'instant':'smooth'})
    }
    closeButton.current?.focus({preventScroll:true})
    const escape=(e:KeyboardEvent)=>{if(e.key==='Escape')close()}
    window.addEventListener('keydown',escape)
    return ()=>window.removeEventListener('keydown',escape)
  },[selected,close,reduced])
  useEffect(()=>{
    const el=viewport.current!
    const motion=matchMedia('(prefers-reduced-motion: reduce)')
    let intersecting=false
    const update=()=>show(intersecting&&!document.hidden)
    const preference=()=>reduce(motion.matches)
    const observer=new IntersectionObserver(([e])=>{intersecting=e.isIntersecting;update()})
    observer.observe(el)
    document.addEventListener('visibilitychange',update)
    motion.addEventListener('change',preference)
    return ()=>{
      observer.disconnect()
      document.removeEventListener('visibilitychange',update)
      motion.removeEventListener('change',preference)
    }
  },[])
  return <section className="office" data-showcase={demoMode} aria-label="Agent Office">
    <div className="office-heading"><h1>Agent Office</h1>
      {demoMode?<strong className="badge">Scene {index+1} of {demo.length}</strong>:
        <Link className="btn" to={active?destination:'/workspace'}>Open workspace <ArrowUpRight size={17}/></Link>}
    </div>
    <StoryBar state={state} index={index} playing={playing} start={start}
      play={p=>{if(p&&ended)start(0);else play(p)}} reduced={reduced||failed}
      follow={follow} toggle={()=>track(!follow)}/>
    <div className="diorama" data-fallback={failed}>
      <div className="office-scroll" ref={viewport} onPointerLeave={()=>hover(null)}>
        {failed?<div className="office-fallback"><img src="/office.svg" alt="Office illustration"/>
          <p>3D is unavailable. Choose an agent below.</p></div>:
        <div className="office-world" aria-hidden="true" style={{cursor:target?'pointer':'grab'}}>
          <SceneBoundary fail={unavailable}><Suspense fallback={<Loading>Opening the office…</Loading>}>
            <Scene story={state} generation={run} frozen={demoMode&&(!playing||!visible)&&!reduced} hover={hover}
              select={id=>id==='meeting'?(demoMode?showShot('meeting'):navigate(destination)):showShot(id)}
              request={request} manual={manual} reduced={reduced} highlight={selected??target}
              animate={visible&&!paused&&!reduced&&(!demoMode||playing)} failed={unavailable}/>
          </Suspense></SceneBoundary>
        </div>}
      </div>
      {!failed && <>
        <div className="office-tools">
          <select aria-label="Camera view" value={selected?'agent':custom?'custom':request.name}
            onChange={e=>showShot(e.target.value as View)}>
            {selected?<option disabled value="agent">Agent focus</option>:custom && <option disabled value="custom">Free view</option>}
            {Object.entries(views).map(([key,label])=><option key={key} value={key}>{label}</option>)}
          </select>
          <button aria-label="Reset camera" title="Reset camera" onClick={()=>showShot('overview')}><Scan/></button>
          {!reduced && !demoMode && <button aria-label={paused?'Resume idle motion':'Pause idle motion'} onClick={()=>pause(!paused)}>{paused?<Play/>:<Pause/>}</button>}
        </div>
        {demoMode?<span className="meeting-link">{state.ready?'Fictional decision ready':`Demo Mode · ${index+1} / ${demo.length}`}</span>:
          <Link className="meeting-link" to={state.ready?routeFor(state):destination}>
            {state.ready?'Decision Brief Ready':meeting} <ArrowUpRight size={15}/></Link>}
        {hint && <div className="office-hint">Drag to rotate · Scroll or pinch to zoom · Shift-drag to pan<button aria-label="Dismiss controls hint" onClick={()=>setHint(false)}><X size={14}/></button></div>}
        {target && !selected && !demoMode && <span className="office-tip">{target==='meeting'?meeting:roles[target][0]}</span>}
      </>}
      {selected && <section className="agent-inspector" aria-labelledby="agent-name">
        <div className="flex items-center justify-between gap-2">
          <h2 id="agent-name">{roles[selected][0]}</h2>
          <button ref={closeButton} aria-label="Close agent panel" onClick={close}><X size={19}/></button>
        </div>
        <small>{demoMode?'Demo Mode · ':''}{state.cast[selected]}</small>
        <p>{roles[selected][1]}</p>
        <Details state={state} role={selected}/>
        {!demoMode && <Link className="btn" to={active?routeFor(state,selected):'/agents'}>
          {active?selected==='consultant'?(state.ready?'Open decision brief':'Open workspace'):'Review activity':'View agents'} <ArrowUpRight size={15}/></Link>}
        {!demoMode&&!active && <Link className="link" to="/workspace">Workspace</Link>}
      </section>}
      <div className="office-team">
        {team.map(({id,ink,icon:Icon})=><button key={id} ref={el=>{selectors.current[id]=el??undefined}} aria-pressed={selected===id} data-over={target===id} onClick={()=>showShot(id)}>
          <span style={{color:ink,background:ink+'15'}}><Icon size={17}/></span><div>{roles[id][0]}<small>{state.cast[id]}</small></div>
        </button>)}
      </div>
    </div>
  </section>
}
