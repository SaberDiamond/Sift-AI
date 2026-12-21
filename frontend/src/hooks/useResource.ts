import {useEffect, useState} from 'react'

// Ignore late responses from a previous route or refresh.
export function useResource<T>(key:string, load:(key:string)=>Promise<T>) {
  const [tick, refresh] = useState(0)
  const [result, set] = useState<{key:string;tick:number;data?:T;error?:Error}>()
  useEffect(()=>{
    let current=true
    load(key).then(data=>{if(current)set({key,tick,data})})
      .catch(error=>{if(current)set({key,tick,error})})
    return ()=>{current=false}
  },[key,load,tick])
  return {
    ...(result?.key===key && result.tick===tick ? result : {}),
    reload:()=>refresh(n=>n+1),
  }
}
