import {useEffect, useState} from 'react'
import {Link, NavLink, Outlet, useLocation} from 'react-router-dom'
import {House, FolderClosed, PanelsTopLeft, UsersRound, LibraryBig, Settings, Plus, PanelLeft, X, Layers3, UserRound} from 'lucide-react'
import {useCases} from '../../context/Cases'
import {Loading} from '../ui'

const links = [
  {to:'/', title:'Home', Icon:House},
  {to:'/cases', title:'Cases', Icon:FolderClosed},
  {to:'/workspace', title:'Workspace', Icon:PanelsTopLeft},
  {to:'/agents', title:'Agents', Icon:UsersRound},
  {to:'/knowledge', title:'Knowledge Base', Icon:LibraryBig},
  {to:'/settings', title:'Settings', Icon:Settings},
]
export function Shell(){
  const {pathname,search}=useLocation()
  const [open,toggle]=useState(false)
  const {active,busy}=useCases()
  const title=links.find(l=>l.to===pathname || pathname.startsWith(l.to+'/'))?.title ?? 'Sift AI'
  useEffect(()=>{
    document.querySelector('main')?.scrollTo(0,0)
    document.title=title+' · Sift AI'
    const escape=(e:KeyboardEvent)=>{if(e.key==='Escape')toggle(false)}
    window.addEventListener('keydown',escape)
    return ()=>window.removeEventListener('keydown',escape)
  },[title,pathname,search])
  return <div className={'shell '+(open?'toggled':'')}>
    {open && <button aria-label="Dismiss menu" className="scrim" onClick={()=>toggle(false)}/>}
    <aside id="sidebar" onClick={e=>{if((e.target as Element).closest('a') && matchMedia('(max-width: 800px)').matches)toggle(false)}}>
      <div className="flex items-center justify-between">
        <Link to="/" className="brand"><img src="/sift.svg" alt="" width="36"/>Sift AI</Link>
        <button className="mobile" onClick={()=>toggle(false)} aria-label="Close navigation"><X/></button>
      </div>
      <Link className="btn new" to="/workspace"><Plus size={19}/>New case</Link>
      <nav aria-label="Main navigation">
        {links.map(({to,title,Icon})=><NavLink key={to} to={to==='/workspace' && active ? to+'/'+active.case_id:to}
          className={({isActive})=>isActive || (to==='/workspace' && pathname.startsWith('/workspace'))?'selected':''}>
          <Icon size={19}/>{title}</NavLink>)}
      </nav>
      <div className="local"><Layers3 size={20}/><div>Local workspace<small>Personal</small></div></div>
    </aside>
    <div className="stage min-w-0">
      <header><button className="menu" aria-label="Toggle navigation" aria-controls="sidebar" onClick={()=>toggle(!open)}><PanelLeft size={19}/></button>
        <span>{title}</span>
        {active && <Link className="truncate text-sm text-slate-500" to={'/workspace/'+active.case_id}> / &nbsp; {active.title}</Link>}
        <div className="profile ml-auto" title="Local reviewer"><UserRound size={18}/></div>
      </header>
      <main>{busy && <Loading>{busy}</Loading>}<Outlet/></main>
    </div>
  </div>
}
