import {Component, useEffect, useRef, type ReactNode, type ComponentProps} from 'react'
import {AlertCircle, LoaderCircle, X} from 'lucide-react'

export function Button({className='', ...props}:ComponentProps<'button'>) {
  return <button type="button" className={'btn '+className} {...props}/>
}
export function Card({className='', ...props}:ComponentProps<'section'>) {
  return <section className={'card '+className} {...props}/>
}
export function Badge({children, tone=''}:{children:ReactNode; tone?:string}) {
  return <span className={'badge '+tone}>{children}</span>
}
export function Loading({children='Loading cases…'}:{children?:ReactNode}) {
  return <div className="flex items-center justify-center gap-2 p-8 text-sm" role="status">
    <LoaderCircle size={17} className="animate-spin"/>{children}</div>
}
export function Problem({error, retry}:{error:Error; retry?:()=>void}) {
  return <div role="alert" className="notice flex flex-wrap items-center gap-3">
    <AlertCircle size={18}/><span className="flex-1 min-w-36">{error.message}</span>
    {retry && <Button className="secondary" onClick={retry}>Reload saved data</Button>}</div>
}
export function Dialog({title, close, children}:{title:string;close:()=>void;children:ReactNode}) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(()=>{ const dialog=ref.current!; dialog.showModal(); return ()=>dialog.close() },[])
  return <dialog ref={ref} onCancel={close} aria-labelledby="dialog-title">
    <div className="flex items-center justify-between gap-3 mb-5">
      <h2 id="dialog-title">{title}</h2><button aria-label="Close" onClick={close}><X size={20}/></button>
    </div>{children}</dialog>
}
export class ErrorBoundary extends Component<{children:ReactNode}> {
  state = {failed:false}
  static getDerivedStateFromError(){return {failed:true}}
  render(){return this.state.failed ? <main className="p-10"><h2>This view couldn’t load.</h2>
    <a className="link" href="/cases">Return to saved cases</a></main> : this.props.children}
}
