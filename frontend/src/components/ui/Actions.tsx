import {useRef, useState, type ReactNode} from 'react'
import {Button,Dialog} from './index'
import {useCases} from '../../context/Cases'
import {RequestError} from '../../api/cases'

export function Confirm({label,title,disabled,children,run,style='',accept='Confirm',prevent=false,onCancel}:{
  label:string;title:string;disabled?:boolean;children:ReactNode;run:()=>void;style?:string;accept?:string;prevent?:boolean;onCancel?:()=>void
}){
  const [open,set]=useState(false)
  function close(){set(false);onCancel?.()}
  return <><Button className={style} disabled={disabled} onClick={()=>set(true)}>{label}</Button>
    {open && <Dialog title={title} close={close}>
      {children}
      <div className="actions justify-end mt-5"><Button className="secondary" onClick={close}>Cancel</Button>
        <Button disabled={disabled||prevent} onClick={()=>{set(false);run()}}>{accept}</Button></div>
    </Dialog>}</>
}

export function useCommand(){
  const {busy,setBusy}=useCases()
  const guard=useRef(false)
  const [error,set]=useState<Error>()
  async function run(label:string, action:()=>Promise<void>){
    if(guard.current||busy)return
    set(undefined)
    guard.current=true
    setBusy(label)
    try{await action()}
    catch(e){set(e instanceof RequestError?e:new Error('Could not complete this action. Check saved data.'))}
    finally{guard.current=false;setBusy('')}
  }
  return {busy:!!busy,run,error,clear:()=>set(undefined)}
}

export function Lines({title,items}:{title:string;items:string[]}){
  return items.length?<div className="lines"><h3>{title}</h3><ul>{items.map((item,i)=><li key={i}>{item}</li>)}</ul></div>:null
}
