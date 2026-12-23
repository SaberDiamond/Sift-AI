import {useEffect,useRef,useState} from 'react'
import {FileText,Paperclip} from 'lucide-react'
import {Link} from 'react-router-dom'
import {intake} from '../../api/cases'
import type {Manifest} from '../../api/cases'
import {Button} from '../ui'

type Failure={name:string;reason:string;file?:File}
export function Attachments({id,version,disabled,onChange}:{
  id:string;version?:number;disabled:boolean;onChange:(m:Manifest|null,working:boolean)=>void
}){
  const [manifest,set]=useState<Manifest|null>(null)
  const [notice,say]=useState('')
  const [loading,load]=useState(true)
  const [error,report]=useState(false)
  const slot='sift:failed:'+id
  const [failed,fail]=useState<Failure[]>(()=>JSON.parse(sessionStorage.getItem(slot)??'[]'))
  const picker=useRef<HTMLInputElement>(null)
  const active=useRef(true)
  function remember(next:Failure[]){
    fail(next)
    if(next.length)sessionStorage.setItem(slot,JSON.stringify(next.map(({name,reason})=>({name,reason}))))
    else sessionStorage.removeItem(slot)
  }
  async function recover(){
    load(true)
    report(false)
    onChange(null,true)
    try{
      const saved=await intake.list(id,version)
      if(!active.current)return
      set(saved)
      onChange(saved,false)
    }catch{if(active.current)report(true)}
    finally{if(active.current)load(false)}
  }
  useEffect(()=>{
    active.current=true
    void recover()
    return ()=>{active.current=false}
  },[id,version])
  async function upload(files:File[]){
    if(!files.length||disabled||loading)return
    let next=manifest
    let problems=failed
    load(true)
    onChange(next,true)
    let indexed=0,reused=0
    for(const file of files){
      if(!active.current)return
      say('Indexing '+file.name+' locally…')
      problems=problems.filter(f=>f.name!==file.name)
      try{
        if(!/\.(pdf|txt|md|markdown)$/i.test(file.name))throw new Error('Choose PDF, TXT or Markdown.')
        if(!file.size||file.size>5*1024*1024)throw new Error('Choose a nonempty file up to 5 MiB.')
        const result=await intake.upload(id,version,file)
        next=result.manifest
        if(result.index_hit)reused++
        else indexed++
      }catch(e){
        problems=[...problems,{name:file.name,reason:e instanceof Error?e.message:'Upload interrupted.',file}]
      }
      if(active.current)remember(problems)
    }
    if(!active.current)return
    set(next)
    say([indexed?'I indexed '+indexed+' file'+(indexed===1?'':'s')+' locally.':'',
         reused?'I reused '+reused+' existing index entr'+(reused===1?'y.':'ies.'):''].join(' '))
    load(false)
    onChange(next,false)
  }
  return <div className="attachments">
    <input ref={picker} type="file" multiple hidden aria-label="Case attachments" accept=".pdf,.txt,.md,.markdown"
      onChange={e=>{void upload(Array.from(e.target.files??[]));e.target.value=''}}/>
    <div className="actions">
      <Button className="secondary" disabled={disabled||loading||error} onClick={()=>picker.current?.click()}>
        <Paperclip size={16}/>Attach files</Button>
      <small>PDF, TXT or Markdown · 5 MiB each · Local to this case</small>
    </div>
    {notice.trim() && <div role="status" className="mt-3">{notice}</div>}
    {error && <div role="alert">I couldn’t check your files. <button type="button" className="link" onClick={()=>void recover()}>Check again</button></div>}
    {manifest && manifest.documents.length>0 && <div className="mt-3">
      {manifest.documents.map(d=><div className="actions" key={d.name}><FileText size={15}/>{d.name}
        <small>Indexed · {d.chunks} passage{d.chunks===1?'':'s'}</small></div>)}
      <Link className="link text-sm" to={'/knowledge?id='+manifest.workspace_id}>View in Knowledge Base</Link>
    </div>}
    {failed.map(f=><div className="notice mt-3" role="alert" key={f.name}>
      I couldn’t index {f.name}. {f.reason}
      <div className="actions">
        {f.file && <button type="button" className="link" disabled={disabled||loading} onClick={()=>void upload([f.file!])}>Retry</button>}
        <button type="button" className="link" disabled={disabled||loading} onClick={()=>picker.current?.click()}>Choose another file</button>
        <button type="button" className="link" onClick={()=>remember(failed.filter(item=>item!==f))}>Dismiss</button>
      </div>
    </div>)}
  </div>
}
