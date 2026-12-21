import {useCases} from '../../context/Cases'
import {companies} from '../../api/cases'
import {useResource} from '../../hooks/useResource'
const valid=/^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/i
export const slot='sift:workspace-ids'
export function remembered():string[]{
  try{const ids=JSON.parse(localStorage.getItem(slot)??'[]')
    return Array.isArray(ids)?ids.filter(id=>typeof id==='string' && valid.test(id)):[]}
  catch{return []}
}

export function SpacePicker({id,choose,empty,all=false}:{id:string;choose:(s:string)=>void;empty:string;all?:boolean}){
  const {data}=useCases()
  const ids=new Set([...remembered(),...(data??[]).map(c=>c.workspace_id),id])
  const profiles=useResource('profiles',companies.list)
  const owners=new Map(profiles.data?.map(c=>[c.workspace_id,c.name]))
  for(const key of owners.keys()){
    if(all)ids.add(key)
    else if(key!==id)ids.delete(key)
  }
  return <label>Document workspace<select value={id} onChange={e=>choose(e.target.value)}>
    <option value="">{empty}</option>
    {[...ids].map(key=>key && <option key={key} value={key}>{owners.has(key)?owners.get(key)+' · ':''}{key}</option>)}
  </select></label>
}
