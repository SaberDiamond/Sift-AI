import {useState} from 'react'
import {Link} from 'react-router-dom'
import type {Agent,Preferences} from '../types/cases'
import {roles} from '../types/workflow'
import {backend} from '../api/workflow'
import {useResource} from '../hooks/useResource'
import {useCases} from '../context/Cases'
import {Button,Card,Loading,Problem} from '../components/ui'
import {Confirm,useCommand} from '../components/ui/Actions'

const agents:Agent[]=['consultant','research','customer_insights','document','data']
const fields=[
  ['methodology','Analysis methodology',100,'RICE, cost-benefit analysis…'],
  ['strategic_priority','Strategic priority',200,'Customer retention first'],
  ['response_style','Response style',100,'Concise, with key trade-offs'],
  ['instructions','Custom instructions',600,'Describe how to evaluate evidence or present findings.']
] as const

function PreferencesForm({agent,initial}:{agent:Agent;initial:Preferences}){
  const [draft,set]=useState(initial)
  const [message,note]=useState('')
  const cmd=useCommand()
  function save(reset:boolean){
    const prefs:Preferences={}
    if(!reset)for(const [key] of fields){
      const v=draft[key]?.trim()
      if(v)prefs[key]=v
    }
    note('')
    void cmd.run('Saving preferences…',async()=>{
      const saved=await backend.save(agent,prefs)
      set(saved);note(reset?'Defaults restored.':'Preferences saved for new cases.')
    })
  }
  return <fieldset className="stack" disabled={cmd.busy}>
    {fields.map(([key,label,max,hint])=><label key={key}>{label}
      <textarea rows={key==='instructions'?4:1} value={draft[key]??''} maxLength={max} placeholder={hint}
        onChange={e=>{note('');set({...draft,[key]:e.target.value})}}/></label>)}
    <div className="actions"><Button onClick={()=>save(false)}>Save preferences</Button>
      <Confirm label="Reset to defaults" title="Clear these preferences?" style="secondary" run={()=>save(true)}>
        <p>Remove saved instructions for {roles[agent][0]}. Existing cases keep their snapshots.</p></Confirm></div>
    <small role="status">{message}</small>{cmd.error && <Problem error={cmd.error}/>}
  </fieldset>
}
function SavedForm({agent}:{agent:Agent}){
  const prefs=useResource(agent,backend.preferences)
  return prefs.error?<Problem error={prefs.error} retry={prefs.reload}/>:prefs.data?
    <PreferencesForm agent={agent} initial={prefs.data[agent]}/>:<Loading>Loading preferences…</Loading>
}
export function Settings(){
  const [agent,set]=useState<Agent>('consultant')
  const {busy}=useCases()
  return <div className="stack"><h1>Agent settings</h1>
    <Card className="panel"><h2>Google Gemini</h2>
      <p>The server uses your locally configured Gemini key and model. Discovery, planning and approved reasoning can send case content and preferences to Google. Keep secrets out of instructions.</p>
      <small>Preferences guide new cases. Case instructions take priority. Local retrieval, arithmetic and approval rules are fixed.</small>
    </Card>
    <Card className="panel">
      <label>Agent<select value={agent} disabled={!!busy} onChange={e=>set(e.target.value as Agent)}>
        {agents.map(a=><option value={a} key={a}>{roles[a][0]}</option>)}</select></label>
      <p>{roles[agent][1]}</p>
      <SavedForm key={agent} agent={agent}/>
    </Card></div>
}
export function Agents(){
  const {data,active}=useCases()
  return <div className="stack"><h1>Agents</h1><Card className="panel">
    <h2>Case activity</h2><p>Choose a case to inspect its recorded tasks and events.</p>
    {active && <Link className="link" to={'/workspace/'+active.case_id+'?view=activity'}>{active.title}</Link>}
    {data?.filter(c=>c!==active).map(c=><div key={c.case_id} className="item"><Link className="link" to={'/workspace/'+c.case_id+'?view=activity'}>{c.title}</Link></div>)}
    {!data?.length && <Link className="link" to="/cases">Go to cases</Link>}</Card>
    <Card className="panel"><h2>Agent responsibilities</h2>{agents.map(a=><div className="item" key={a}>
      <h3>{roles[a][0]}</h3><small>{roles[a][1]}</small></div>)}<Link className="link" to="/settings">Edit preferences</Link></Card></div>
}
