import {useState} from 'react'
import {Link,useSearchParams} from 'react-router-dom'
import {Database,FileText,Upload} from 'lucide-react'
import {companies} from '../api/cases'
import {CompanyLibrary} from '../components/cases/Company'
import {SpacePicker,remembered,slot} from '../components/cases/SpacePicker'
import {useCases} from '../context/Cases'
import {useResource} from '../hooks/useResource'
import {backend} from '../api/workflow'
import {Button,Card,Loading,Problem} from '../components/ui'
import {Confirm,useCommand} from '../components/ui/Actions'

const valid=/^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/i
function Documents({id}:{id:string}){
  const {data,error,reload}=useResource(id,backend.stats)
  const profiles=useResource('profiles',companies.list)
  const owner=profiles.data?.find(c=>c.workspace_id===id)
  const {data:cases}=useCases()
  const [doc,set]=useState<File>()
  const [note,notify]=useState('')
  const cmd=useCommand()
  if(error)return <Problem error={error} retry={reload}/>
  if(!data)return <Loading>Reading index…</Loading>
  const linked=cases?.filter(c=>c.workspace_id===id)??[]
  const warning=<p>Changing indexed content invalidates retrieval caches and blocks linked workflows. A new case may be required. Saved case records are retained.</p>
  const replacing=data.documents.some(d=>d.name===doc?.name)
  return <div className="stack">
    <Card className="panel"><h2>{owner?owner.name+' · Company documents':'Workspace index'}</h2><p>{id}</p>
      <div className="metrics"><span>SQLite BM25</span><span>Revision {data.revision}</span>
        <span>Documents · {data.documents.length}</span><span>{data.hits} cache hits</span><span>{data.misses} misses</span>
        <span>Duplicate uploads · {data.duplicates}</span></div>
      <div className="item">
        <h3>Semantic index · {data.pending_chunks?'Pending':data.documents.length?'Ready':'Empty'}</h3>
        <small>{data.embedding_model} · {data.embedding_dimensions} dimensions · {data.pending_chunks} distinct chunks pending</small>
        {Object.entries(data.embedding_usage).map(([kind,u])=><small key={kind}>
          {kind} · {u.requests} requests · {u.inputs} inputs · {u.failures} failures · last attempt {u.status.replaceAll('_',' ')}
        </small>)}
        <p>{data.last_search?'Last retrieval · '+data.last_search.mode+(data.last_search.reason?' fallback · '+data.last_search.reason.replaceAll('_',' '):''):
          'Keyword search is local. Hybrid search requires a complete index and approval on the task.'}</p>
        {data.pending_chunks>0 && <Confirm label="Index next batch" title="Send document passages to Gemini?" disabled={cmd.busy}
          accept="Authorize indexing" run={()=>cmd.run('Indexing semantic batch…',async()=>{
            const result=await backend.index(id,data.revision)
            notify(result.error?'Indexing failed · '+result.error.replaceAll('_',' ')+'. Keyword search remains available.':result.indexed+' embeddings stored locally.')
            reload()
          })}>
          <p>Up to {Math.min(data.pending_chunks,data.batch_limit)} pending passages from this workspace will be sent to Google Gemini in one request. This may include private information and consume quota. Only proceed with permission to share all pending documents.</p>
        </Confirm>}
      </div>
      {linked.length>0 && <div className="notice mt-4">{warning}Linked cases
        {linked.map(c=><Link className="block underline" key={c.case_id} to={'/workspace/'+c.case_id+'?view=evidence'}>{c.title}</Link>)}</div>}
      <p>PDF, TXT or Markdown · up to 5 MiB. Indexing runs locally. Retrieve passages through an approved document task.</p>
      <div className="actions">
        <label className="btn secondary file-picker"><Upload size={16}/>Choose file
          <input type="file" className="sr-only" accept=".pdf,.txt,.md,.markdown" disabled={cmd.busy}
            onChange={e=>{set(e.target.files?.[0]);e.target.value='';notify('');cmd.clear()}}/></label>
        {doc && <><span>{doc.name}</span>
          {!doc.size || doc.size>5*1024*1024 || !/^[\p{L}\p{N}_][\p{L}\p{N}_ .()-]{0,150}\.(pdf|txt|md|markdown)$/iu.test(doc.name)?
            <small>Choose a nonempty supported file with a plain filename within the size limit.</small>:
            <Confirm label={replacing?'Replace document':'Index document'} title={replacing?'Replace this document?':'Index this document?'}
              disabled={cmd.busy} run={()=>cmd.run('Indexing document…',async()=>{
                const result=await backend.upload(id,doc)
                notify(result.index_hit?'Reused indexed content.':result.chunks_indexed+' chunks indexed.')
                set(undefined);reload()
              })}><p>{doc.name}</p>{warning}</Confirm>}</>}
      </div>
      {note && <p role="status">{note}</p>}
      {cmd.error && <Problem error={cmd.error} retry={()=>{cmd.clear();reload()}}/>}
    </Card>
    <Card className="panel"><h2>Indexed documents</h2>
      {!data.documents.length && <p>No documents in this workspace.</p>}
      {data.documents.map(d=><div key={d.name} className="item actions">
        <FileText size={19}/><div className="flex-1 min-w-32">{d.name}<small>Indexed {new Date(d.indexed_at).toLocaleString()} · Semantic {d.embedded}/{d.chunks} chunks</small></div>
        <Confirm label="Remove" style="secondary danger" title="Remove from this index?" accept="Remove document"
          disabled={cmd.busy} run={()=>cmd.run('Removing document…',async()=>{
            await backend.remove(id,d.name);notify('Removed '+d.name);reload()
          })}><p>{d.name}</p>{warning}</Confirm></div>)}
    </Card>
  </div>
}
export function Knowledge(){
  const [params]=useSearchParams()
  const isCompanies=params.get('view')==='companies'
  return <div className="stack"><h1>Knowledge Base</h1>
    <div className="tabs">
      <Link to="/knowledge" aria-current={!isCompanies?'page':undefined}>Document workspaces</Link>
      <Link to="/knowledge?view=companies" aria-current={isCompanies?'page':undefined}>Companies</Link>
    </div>
    {isCompanies?<CompanyLibrary/>:<Workspaces/>}
  </div>
}

function Workspaces(){
  const [params,setParams]=useSearchParams()
  const selected=params.get('id')??''
  const id=valid.test(selected)?selected:''
  const [manual,set]=useState('')
  const cmd=useCommand()
  function select(next:string){
    cmd.clear()
    setParams(next?{id:next}:{})
  }
  function remember(next:string){
    select(next)
    try{localStorage.setItem(slot,JSON.stringify([...new Set([next,...remembered()])]))}
    catch{ /* The workspace URL remains usable without browser storage. */ }
  }
  return <div className="stack">
    <div className="actions justify-between"><h2>Document workspaces</h2>
      <Button disabled={cmd.busy} onClick={()=>cmd.run('Creating workspace…',async()=>remember((await backend.createSpace()).workspace_id))}>
        <Database size={17}/>Create workspace</Button></div>
    <Card className="panel">
      <SpacePicker all id={id} choose={select} empty="Select a workspace"/>
      <small className="mt-2">Includes linked cases and IDs remembered in this browser. Bookmark the workspace URL to reopen it elsewhere.</small>
      <details className="mt-3"><summary>Open another workspace by ID</summary>
        <form className="actions" onSubmit={e=>{e.preventDefault();if(valid.test(manual))void cmd.run('Checking workspace…',async()=>{
          await backend.stats(manual);remember(manual);set('')
        })}}><input aria-label="Workspace ID" placeholder="Workspace UUID" value={manual} onChange={e=>set(e.target.value.trim().toLowerCase())}/>
          <Button type="submit" disabled={!valid.test(manual)||cmd.busy}>Open</Button></form>
      </details>
      {cmd.error && <Problem error={cmd.error}/>}
    </Card>
    {id && <Documents key={id} id={id}/>}
  </div>
}
