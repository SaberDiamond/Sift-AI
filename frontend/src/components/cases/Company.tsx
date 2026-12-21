import {useState} from 'react'
import {Link} from 'react-router-dom'
import {Building2,Plus} from 'lucide-react'
import {companies} from '../../api/cases'
import type {Company,Background} from '../../types/cases'
import {useResource} from '../../hooks/useResource'
import {useCases} from '../../context/Cases'
import {Button,Card,Dialog,Loading,Problem} from '../ui'
import {Confirm,useCommand} from '../ui/Actions'
import {SpacePicker} from './SpacePicker'

const labels=[
  ['name','Company name',120],['industry','Industry',150],['product','Product or service',1000],
  ['target_customers','Target customers',600],['business_model','Business model',600],
  ['strategic_priorities','Strategic priorities',600],['notes','Additional context',1000],
] as const
const empty:Background={name:'',industry:'',product:'',target_customers:'',business_model:'',strategic_priorities:'',notes:''}

export function BackgroundDetails({company:c}:{company:Company}){
  return <details className="text-left"><summary>{c.name} · Company background v{c.version}</summary>
    <small>User-provided context. Case details take priority. Verify claims before relying on them.</small>
    <dl>{labels.map(([k,label])=>c[k] && <div key={k}><dt>{label}</dt><dd>{c[k]}</dd></div>)}</dl>
    <Link className="link" to={'/knowledge?id='+c.workspace_id}>Company documents →</Link>
  </details>
}

export function Snapshot({company}:{company:Company}){
  const current=useResource(company.company_id,companies.get)
  return <Card className="panel mb-4">
    <BackgroundDetails company={company}/>
    {current.error && <small>Current profile unavailable. This case keeps its original snapshot.</small>}
    {current.data && current.data.version!==company.version && <small>Profile v{current.data.version} is available for new cases. This snapshot stays unchanged.</small>}
  </Card>
}

function Editor({company,close,saved}:{company?:Company;close:()=>void;saved:(c:Company)=>void}){
  const [draft,set]=useState<Background>(()=>{
    const fields={...empty}
    if(company)for(const [key] of labels)fields[key]=company[key]
    return fields
  })
  const [workspace,choose]=useState(company?.workspace_id??'')
  const cmd=useCommand()
  return <Dialog title={company?'Edit company':'Create company'} close={()=>{if(!cmd.busy)close()}}>
    <form className="stack" onSubmit={e=>{
      e.preventDefault()
      if(!draft.name.trim())return
      void cmd.run('Saving profile…',async()=>saved(company?await companies.update(company,draft,workspace):
        await companies.create(draft,workspace||undefined)))
    }}>
      <small>Saved locally. This background can be shared with Gemini when you authorize a linked case. Omit secrets.</small>
      {labels.map(([k,label,max])=><label key={k}>{label}
        <textarea rows={max<200?1:2} required={k==='name'} value={draft[k]} maxLength={max}
          onChange={e=>set({...draft,[k]:e.target.value})}/></label>)}
      <SpacePicker id={workspace} choose={choose} empty={company?'Choose a workspace':'Create a dedicated workspace'}/>
      <small>Use a dedicated index. Once assigned, a workspace stays reserved for that company to protect historical cases.</small>
      {cmd.error && <Problem error={cmd.error}/>}
      <Button type="submit" disabled={cmd.busy||!draft.name.trim()||!!company&&!workspace}>{company?'Save changes':'Create profile'}</Button>
    </form>
  </Dialog>
}

export function ProfileChoice({company,choose}:{company?:Company;choose:(c?:Company)=>void}){
  const list=useResource('profiles',companies.list)
  const [editing,set]=useState(false)
  return <div className="stack mb-5 text-left">
    <div className="actions">
      <label className="flex-1 min-w-40">Company (optional)
        <select value={company?.company_id??''} onChange={e=>choose(list.data?.find(c=>c.company_id===e.target.value))}>
          <option value="">Continue without a company</option>
          {company && !list.data?.some(c=>c.company_id===company.company_id) && <option value={company.company_id}>{company.name}</option>}
          {list.data?.map(c=><option key={c.company_id} value={c.company_id}>{c.name} · v{c.version}</option>)}
        </select></label>
      <Button className="secondary self-end" onClick={()=>set(true)}><Plus size={16}/>New company</Button>
    </div>
    {list.error && <Problem error={list.error} retry={list.reload}/>}
    {company && <BackgroundDetails company={company}/>}
    {editing && <Editor close={()=>set(false)} saved={c=>{set(false);choose(c);list.reload()}}/>}
  </div>
}

export function CompanyLibrary(){
  const list=useResource('profiles',companies.list)
  const {data:cases}=useCases()
  const [edit,set]=useState<Company|'new'>()
  const cmd=useCommand()
  return <div className="stack">
    <div className="actions justify-between"><h2>Company profiles</h2>
      <Button disabled={cmd.busy} onClick={()=>set('new')}><Plus size={17}/>New company</Button></div>
    {edit && <Editor company={edit==='new'?undefined:edit} close={()=>set(undefined)} saved={()=>{set(undefined);list.reload()}}/>}
    {cmd.error && <Problem error={cmd.error} retry={()=>{cmd.clear();list.reload()}}/>}
    {list.error?<Problem error={list.error} retry={list.reload}/>:!list.data?<Loading>Loading profiles…</Loading>:
      !list.data.length?<Card className="empty"><span className="tile"><Building2/></span>
        <h3>No companies yet</h3><p>Save background and reuse indexed documents across cases.</p></Card>:
      list.data.map(c=>{
        const linked=cases?.filter(item=>item.company_id===c.company_id)
        return <Card key={c.company_id} className="panel stack">
          <div className="actions justify-between"><div><h2>{c.name}</h2><small>{c.industry}</small></div>
            <div className="actions">
              <Button className="secondary" disabled={cmd.busy} onClick={()=>set(c)}>Edit</Button>
              <Confirm label="Delete" title="Delete company profile?" accept="Delete profile" style="secondary danger"
                disabled={cmd.busy} run={()=>cmd.run('Deleting profile…',async()=>{await companies.remove(c);list.reload()})}>
                <p>{c.name} will no longer be available for new cases. Existing case snapshots, decisions and document indexes are retained. Save the workspace link before deleting.</p>
                <small>{c.workspace_id}</small>
              </Confirm></div></div>
          <BackgroundDetails company={c}/>
          <Link className="link justify-self-start" to={'/knowledge?id='+c.workspace_id}>Manage documents →</Link>
          <div><h3>Linked cases</h3>
            {linked?.length?linked.map(item=><div key={item.case_id} className="mt-2">
              <Link className="link" to={'/workspace/'+item.case_id}>{item.title} · profile v{item.company_version}</Link></div>):
              <small>{linked?'No linked cases yet.':'Open Cases to check linked cases.'}</small>}</div>
        </Card>
      })}
  </div>
}
