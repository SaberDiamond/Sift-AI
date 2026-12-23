import {Fragment,useEffect,useRef,type ReactNode} from 'react'
import {Sparkles} from 'lucide-react'
import type {CaseView} from '../../types/cases'

function Questions({items}:{items:CaseView['questions']}){
  return <div className="consultant-message">
    <h3 className="actions"><Sparkles size={16}/>Consultant</h3>
    {items.map(q=><div className="question" key={q.question}>
      <strong>{q.question}</strong>
      <p>If unanswered · {q.fallback}</p>
    </div>)}
  </div>
}

export function Conversation({c,children}:{c:CaseView;children:ReactNode}){
  const turns=c.conversation??[]
  const current=useRef<HTMLDivElement>(null)
  const lastVersion=useRef(c.version)
  useEffect(()=>{
    if(lastVersion.current!==c.version)current.current?.scrollIntoView({block:'start'})
    lastVersion.current=c.version
  },[c.version])
  const history=<>
    {turns[0]?.kind!=='description' && <small>Earlier messages were not recorded for this case. The saved brief is available below.</small>}
    {turns.map(t=><Fragment key={t.version}>
      {t.text && <div className="user-message"><strong>You</strong><div>{t.text}</div></div>}
      {t.sources?.length && <div className="turn-sources">
        {t.sources.map(s=><small key={s.chunk_id}>{s.document}{s.page?' · page '+s.page:''} · {s.simulated?'Simulated':'Unverified'}</small>)}
      </div>}
      {t.version<c.version && t.questions.length>0 && <Questions items={t.questions}/>}
      {t.kind==='correction' && <small className="turn-event">You saved corrections · Brief v{t.version}</small>}
      {t.kind==='approval' && <small className="turn-event">You approved the case brief · v{t.version}</small>}
    </Fragment>)}
  </>
  return <section className="conversation stack" aria-label="Consultant conversation">
    {c.status==='approved'?<details className="thread-history"><summary>Discovery conversation</summary>
      <div className="stack mt-4">{history}</div></details>:history}
    <div className="stack current-turn" ref={current}>
      {c.questions.length>0 && <Questions items={c.questions}/>}
      {children}
    </div>
  </section>
}
