import {Link} from 'react-router-dom'
import {useCases} from '../context/Cases'
import {destination,finding,type Story} from './activity'
import type {Role} from './team'

export function StoryBar({state,playing,index,start,play,follow,toggle,reduced}:{
  state:Story;playing:boolean;index:number;start:(n:number)=>void;play:(p:boolean)=>void
  follow:boolean;toggle:()=>void;reduced:boolean
}){
  const {active,select,data,error,reload}=useCases()
  return <div className="story-bar" data-demo={index>=0}>
    {index>=0?<><b>Demo Mode · Fictional</b>
      <button onClick={()=>play(!playing)}>{playing?'Pause':'Play'}</button>
      <button onClick={()=>start(0)}>Restart</button>
      <button onClick={()=>start(-1)}>Exit</button>
    </>:<>
      <select aria-label="Active office case" value={active?.case_id??''} onChange={e=>select(e.target.value)}>
        <option value="">Choose a saved case</option>
        {data?.map(c=><option key={c.case_id} value={c.case_id}>{c.title}</option>)}
      </select>
      {error&&<button onClick={reload}>Retry case list</button>}
      <button onClick={()=>start(0)}>Demo Mode</button>
    </>}
    {!reduced&&<label><input type="checkbox" checked={follow} onChange={toggle}/> Follow camera</label>}
    <div role="status">{index<0&&active?<Link className="link" to={destination(state)}>{state.stage} →</Link>:state.stage}</div>
  </div>
}

export function Details({state,role}:{state:Story;role:Role}){
  const tasks=state.tasks.filter(t=>t.capability===role)
  const event=state.events.filter(e=>e.agent===role&&e.usage).at(-1)
  return <div className="office-detail">
    {tasks.map(t=><div key={t.task_id}><b>{t.title}</b> · {t.status}
      {t.duration_ms!=null&&<small>{t.duration_ms} ms · {t.tool_invocations} tool calls
        {t.cache_hit!=null&&(t.cache_hit?' · Cache hit':' · Cache miss')}</small>}
      {t.error&&<small>{t.error}</small>}
      {finding(t)&&<small>{finding(t)}</small>}
    </div>)}
    {event&&<small>Last {event.stage} · {event.outcome} · {event.duration_ms} ms
      {event.usage?.total_tokens!=null&&' · '+event.usage.total_tokens+' tokens'}
      {event.cache_hit&&' · Cache hit'}</small>}
    {state.stage==='Workflow interrupted'&&<small>Interrupted · Check saved activity.</small>}
  </div>
}
