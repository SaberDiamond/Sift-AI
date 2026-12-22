import {createContext, useContext, useState, useCallback, type ReactNode} from 'react'
import {cases} from '../api/cases'
import {useResource} from '../hooks/useResource'
import type {Summary} from '../types/cases'

interface Library {
  data?:Summary[]
  error?:Error
  reload:()=>void
  active?:Summary
  select:(id:string)=>void
  busy:string
  setBusy:(label:string)=>void
}
const Context = createContext<Library|null>(null)
export function CaseProvider({children}:{children:ReactNode}) {
  const library = useResource('library', cases.list)
  const [id,setId]=useState(()=>{try{return sessionStorage.getItem('sift:active')||''}catch{return ''}})
  const select=useCallback((next:string)=>{
    setId(next)
    try{sessionStorage.setItem('sift:active',next)}catch{/* Session storage is optional. */}
  },[])
  const [busy,setBusy] = useState('')
  const active = library.data?.find(c=>c.case_id===id)
  return <Context.Provider value={{...library,active,select,busy,setBusy}}>{children}</Context.Provider>
}
export const useCases = ()=>useContext(Context)!
