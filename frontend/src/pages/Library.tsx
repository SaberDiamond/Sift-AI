import {Office} from '../office/Office'
import {useState} from 'react'
import {Link} from 'react-router-dom'
import {ArrowRight, ChevronRight, FolderOpen, Plus, Search, Files} from 'lucide-react'
import {useCases} from '../context/Cases'
import {Badge, Card, Loading, Problem} from '../components/ui'
import type {Summary} from '../types/cases'

export const labels={review:'In review',clarifying:'Clarifying',approved:'Approved'}
function Row({item}:{item:Summary}) {
  const stage=item.interrupted?'Interrupted':item.has_pending?'Pending':labels[item.status]
  return <Link className="case-row" to={'/workspace/'+item.case_id}>
    <span className="tile"><Files size={20}/></span>
    <div className="min-w-0 flex-1"><h3 className="truncate">{item.title}</h3>
      <small>{item.company_name && item.company_name+' · '}Updated {new Date(item.updated_at).toLocaleString(undefined,{dateStyle:'medium', timeStyle:'short'})}</small></div>
    <Badge tone={stage==='Approved'?'green':item.interrupted?'amber':''}>{stage}</Badge>
    <ChevronRight size={17}/></Link>
}
export function Library({recent=false}:{recent?:boolean}){
  const {data,error,reload}=useCases()
  const [filter,set]=useState('')
  const rows=recent?data?.slice(0,4):data?.filter(c=>(c.title+' '+(c.company_name??'')).toLowerCase().includes(filter.trim().toLowerCase()))
  return <section>
    <div className="flex items-center justify-between gap-3 mb-5">
      {recent?<><h2>Recent cases</h2><Link className="link" to="/cases">View all cases <ArrowRight size={16}/></Link></>:
        <><h1>Cases</h1><Link className="btn" to="/workspace"><Plus size={18}/>New case</Link></>}
    </div>
    {!recent && <label className="search mb-5"><Search size={18}/><input type="search" aria-label="Search cases" placeholder="Search cases" value={filter} onChange={e=>set(e.target.value)}/></label>}
    <Card className="overflow-hidden">
      {error?<Problem error={error} retry={reload}/>:!rows?<Loading/>:rows.length?rows.map(item=><Row key={item.case_id} item={item}/>)
        : <div className="empty"><span className="tile"><FolderOpen size={26}/></span>
          <h3>{filter?'No matching cases':'No cases yet'}</h3>
          <p>{filter?'Try another search.':'Your saved cases will appear here.'}</p>
          {!filter && <Link className="link" to="/workspace"><Plus size={16}/>Create your first case</Link>}</div>}
    </Card>
  </section>
}
export function Home(){
  return <><Office/><Library recent/></>
}
