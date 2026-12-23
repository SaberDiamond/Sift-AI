import {human,roles,type Task,type Finding} from '../../types/workflow'
import type {Activity} from '../../types/cases'
import {Badge,Card} from '../ui'

export function Passage({finding:f}:{finding:Finding}){
  return <div className="item">
    {f.url?.startsWith('https://')?<><a className="link" target="_blank" rel="noreferrer" href={f.url}>{f.title} ↗</a>
      <small>Unverified search excerpt · {f.retrieved_at}</small></>:
      <small>{f.simulated?'Simulated passage':'Retrieved passage'} · {f.document} {f.page?' · page '+f.page:''} · {f.chunk_id}</small>}
    <blockquote>{f.evidence}</blockquote></div>
}

export function Findings({task:t}:{task:Task}){
  return <>
    {t.result?.retrieval_mode && <small>Retrieval · {t.result.retrieval_mode} · Embedding requests {t.result.embedding_requests}
      {t.result.fallback_reason && ' · Fallback: '+human(t.result.fallback_reason)}</small>}
    {t.error && <div className="notice">{human(t.error)}</div>}
    {t.comparison && <div className="stack">
      <strong>Scenario comparison · source {t.dependencies.join(', ')}</strong>
      <p>{t.scenario_assumptions}</p>
      {t.comparison.map(o=><div className="item" key={o.inputs.name}>
        <strong>{o.inputs.name} · Modeled net-ARR proxy ${o.net_arr_proxy}</strong>
        <p>Expected added ARR ${o.expected_arr} · Expected cost ${o.expected_cost}</p>
        <small>ARR given launch ${o.conditional_arr} · Expected launch cost ${o.expected_launch} · Spend if passed ${o.pass_spend}</small>
        {o.sensitivity.map(s=><p key={s}>{s}</p>)}
      </div>)}
    </div>}
    {t.build && <p>{t.simulated?'Simulated scenario · ':''}Build ${t.build.number} · source {1+t.build.source_index}
      {t.value!=null && t.source_index!=null && <> · Launch ${t.value} · source {1+t.source_index}</>}</p>}
    {!t.build && t.value!=null && <p>{t.simulated?'Simulated scenario':t.verification==='human_verified'?'Human-verified number':'Calculated value'} · <strong>{t.calculation?.inputs.some(x=>typeof x!=='number' && x.component==='build')?'$':''}{t.value}{t.calculation?.operation==='roi_percent'?'%':''}</strong></p>}
    {t.result?.summary && <p>{t.result.summary}</p>}
    {t.result?.findings?.map((f,i)=><Passage key={i} finding={f}/>)}
    {!!t.result?.simulated_themes?.length && <div className="notice">Simulated feedback · exploratory only. These are not verified customer responses.
      {t.result.simulated_themes.map((theme,i)=><details key={i}><summary>{theme.topic} {theme.record_count && ' · '+theme.record_count+' simulated records'} {theme.mixed_signals?'· Mixed signals':''}</summary>
        {theme.evidence.map((s,j)=><div key={j}><small>{s.source} · {s.reference}</small><blockquote>{s.excerpt}</blockquote></div>)}</details>)}</div>}
    {t.result?.themes?.map((theme,i)=><details key={i}><summary>{theme.topic} · {theme.record_count??'Unknown'} records {theme.mixed_signals?'· Mixed signals':''}</summary>
      {theme.evidence.map((s,j)=><div key={j}><small>{s.origin} · {s.source} · {s.reference}</small><blockquote>{s.excerpt}</blockquote></div>)}</details>)}
  </>
}
export function ActivityView({activity,tasks}:{activity:Activity;tasks:Task[]}){
  return <div className="stack">
    {activity.pending.map((p,i)=><div key={i} className="notice">{human(p.stage)} · {p.status} · since {new Date(p.started_at).toLocaleString()}</div>)}
    {tasks.map(t=><Card className="panel" key={t.task_id}>
      <div className="actions justify-between"><h3>{roles[t.capability][0]} · {t.task_id}</h3><Badge>{t.status}</Badge></div>
      <small>{roles[t.capability][1]}</small><p>{t.title}</p>
      {t.duration_ms!=null && <div className="metrics"><span>{t.duration_ms} ms</span><span>Tools {t.tool_invocations}</span>
        <span>Model calls · {t.model_calls}</span><span>Tokens · {t.input_tokens} in · {t.output_tokens} out</span>
        {t.cache_hit!=null && <span>Cache {t.cache_hit?'hit':'miss'}</span>}</div>}
      <Findings task={t}/></Card>)}
    <Card className="panel"><h2>Activity log</h2>
      {!activity.events.length && <p>No events recorded.</p>}
      {[...activity.events].reverse().map(e=><div key={e.id} className="item">
        <div className="actions justify-between"><strong>{roles[e.agent??'consultant']?.[0]??e.agent} · {human(e.stage)} {e.task_id}</strong>
          <Badge>{human(e.outcome??'recorded')}</Badge></div>
        <small>{new Date(e.created_at).toLocaleString()} {e.action && ' · '+e.action}</small>
        <div className="metrics">
          {e.duration_ms!=null && <span>{e.duration_ms} ms</span>}
          {e.model_calls!=null && <span>Model calls · {e.model_calls}</span>}
          {e.tool_invocations!=null && <span>{e.tool_invocations} tool calls</span>}
          {e.cache_hit!=null && <span>Cache {e.cache_hit?'hit':'miss'}</span>}
          {e.usage && <span>Tokens · {e.usage.input_tokens??'—'} in / {e.usage.output_tokens??'—'} out / {e.usage.total_tokens??'—'} total</span>}
          {e.estimated_cost_usd!=null && <span>Est. ${e.estimated_cost_usd.toFixed(6)}</span>}
        </div>
        <small>{[e.error,e.provider_http_status,e.provider_category,e.validation_path,e.validation_reason].filter(Boolean).join(' · ')}</small>
      </div>)}
    </Card></div>
}
