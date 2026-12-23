import {useState} from 'react'
import {roles,type Task,type Review,type Workflow,type RecordInput} from '../../types/workflow'
import {Button,Dialog} from '../ui'

export function Assignment({task:t,w,close,submit}:{task:Task;w:Workflow;close:()=>void;submit:(r:Review)=>void}){
  const f=t.insights
  const source=t.document||t.research
  const [kind,setKind]=useState(t.capability==='review_only'?'data':t.capability)
  const [hybrid,semantic]=useState(t.document?.hybrid??false)
  const [query,setQuery]=useState(source?.query??'')
  const [metric,setMetric]=useState(source?.metric??'')
  const [count,setCount]=useState(t.document?.limit??t.research?.source_limit??2)
  const [output,setOutput]=useState(t.expected_output)
  const [operation,op]=useState(t.calculation?.operation??'sum')
  const [inputs,setInputs]=useState(t.calculation?.inputs.map(v=>typeof v==='number'?v:v.task_id+(v.component==='build'?'.build':'')).join(', ')??'')
  const [doc,setDoc]=useState(f?.document_task??t.research?.document_task??'')
  const [dataset,name]=useState(f?.dataset??'')
  const [records,setRecords]=useState<RecordInput[]>(f?.records??[])
  const [retain,keep]=useState(f?.retain_unmatched??false)
  const [error,warn]=useState('')
  const earlier=w.tasks.filter(x=>x.task_id<t.task_id && x.status!=='rejected')
  const docs=earlier.filter(x=>x.document)
  const numbers=earlier.filter(x=>operation==='expected_net_arr' ? x.document?.arr_alternatives?.length :
    (x.calculation && x.calculation.operation!=='expected_net_arr')||x.research?.metric||x.document?.metric)
  function save(){
    const base={action:'revise' as const,expected_output:output.trim()}
    if(!base.expected_output)return warn('Enter an expected output.')
    if(kind==='data'){
      const parts=inputs.split(',').map(s=>s.trim())
      if(parts.length>100 || (['multiply','subtract','ratio','roi_percent'].includes(operation)&&parts.length!==2))return warn('Use two inputs for multiplication, subtraction, ratio or ROI, and at most 100 otherwise.')
      const values=parts.map(s=>numbers.some(x=>x.task_id===s)?{task_id:s}:
        numbers.some(x=>x.document?.cost_feature && x.task_id+'.build'===s)?
          {task_id:s.split('.')[0],component:'build' as const}:Number(s))
      if(parts.includes('') || values.some(n=>typeof n==='number' && (!Number.isFinite(n)||Math.abs(n)>1e15)))
        return warn('Enter numbers or eligible earlier task IDs separated by commas.')
      submit({...base,calculation:{capability:'data',operation,inputs:values}})
    }else if(kind==='customer_insights'){
      if(!doc && !records.length)return warn('Add feedback or select a document task.')
      if(records.length && (!dataset.trim()||records.some(r=>!r.text.trim())))return warn('Name the dataset and complete each record.')
      submit({...base,insights:{capability:kind,records,dataset:records.length?dataset.trim():undefined,document_task:doc||undefined,retain_unmatched:retain}})
    }else{
      if(!query.trim())return warn('Enter a query.')
      const common={query:query.trim(),metric:metric.trim()||undefined}
      if(kind==='document')submit({...base,document:{capability:kind,...common,arr_alternatives:t.document?.arr_alternatives,customer_evidence:t.document?.customer_evidence,cost_feature:t.document?.cost_feature,limit:count,hybrid}})
      else submit({...base,research:{capability:'research',...common,source_limit:count,document_task:doc||undefined}})
    }
  }
  return <Dialog title={'Assign '+t.task_id} close={close}>
    <form className="stack" onSubmit={e=>{e.preventDefault();save()}}>
      <label>Specialist<select value={kind} onChange={e=>{setKind(e.target.value as typeof kind);setCount(2);warn('')}}>
        {['data','research','document','customer_insights'].map(k=><option value={k} key={k}
          disabled={!w.workspace_id && ['document','customer_insights'].includes(k)}>{roles[k][0]}</option>)}</select></label>
      <small>{roles[kind][1]} {!w.workspace_id && 'Document and feedback tasks require a linked workspace.'}</small>
      {kind==='data' && <>
        <label>Calculation<select value={operation} onChange={e=>op(e.target.value as typeof operation)}>
          {t.calculation?.operation==='expected_net_arr' && <option value="expected_net_arr">Modeled net-ARR comparison</option>}
          <option value="sum">Sum</option><option value="mean">Mean</option><option value="ratio">Ratio (numerator, denominator)</option>
          <option value="multiply">Multiply</option><option value="subtract">Subtract (first minus second)</option>
          <option value="roi_percent">ROI % (benefit, cost)</option></select></label>
        <label>Inputs<input required value={inputs} placeholder="Example: t1, 120" onChange={e=>setInputs(e.target.value)}/></label>
        <small>Comma-separated numbers are assumptions. Eligible task IDs: {numbers.map(t=>t.task_id).join(', ')||'none'}.</small></>}
      {kind==='document' && <label><input type="checkbox" checked={hybrid} onChange={e=>semantic(e.target.checked)}/>
        Hybrid retrieval · allow the query to go to Gemini for embedding after approval. Uses keywords if the index is incomplete or unavailable.</label>}
      {(kind==='research'||kind==='document') && <>
        <label>{kind==='research'?'Public Brave Search query · exclude private data':'Local search terms'}
          <input maxLength={300} required value={query} onChange={e=>setQuery(e.target.value)}/></label>
        <label>Maximum results<input type="number" min="1" max={kind==='research'?3:5} required value={count} onChange={e=>setCount(Number(e.target.value))}/></label>
        <label>Metric and units for numerical reuse (optional)<input maxLength={1000} value={metric} onChange={e=>setMetric(e.target.value)}/></label></>}
      {(kind==='research'||kind==='customer_insights') && <label>Earlier document task<select value={doc} onChange={e=>setDoc(e.target.value)}>
        <option value="">None</option>{docs.map(x=><option key={x.task_id} value={x.task_id}>{x.task_id} · {x.title}</option>)}</select></label>}
      {kind==='customer_insights' && <>
        <label>Dataset name<input value={dataset} maxLength={100} onChange={e=>name(e.target.value)}/></label>
        {records.map((r,i)=>{
          const change=(value:Partial<RecordInput>)=>setRecords(records.map(row=>row===r?{...r,...value}:row))
          return <fieldset key={r.record_id}><legend>Record {i+1}</legend>
            <select aria-label="Feedback type" value={r.kind} onChange={e=>change({kind:e.target.value as RecordInput['kind']})}>
              {['review','survey','ticket','interview'].map(v=><option key={v}>{v}</option>)}</select>
            <select aria-label="Origin" value={r.origin} onChange={e=>change({origin:e.target.value as RecordInput['origin']})}>
              {['note','direct','assumption','simulation'].map(v=><option key={v}>{v}</option>)}</select>
            <textarea aria-label="Feedback text" required maxLength={1000} value={r.text} onChange={e=>change({text:e.target.value})}/>
            <button className="link" type="button" onClick={()=>setRecords(records.filter(row=>row!==r))}>Remove record</button>
          </fieldset>})}
        <Button className="secondary" disabled={records.length>=100} onClick={()=>setRecords([...records,{record_id:crypto.randomUUID(),origin:'note',kind:'review',text:''}])}>Add feedback record</Button>
        <label><input type="checkbox" checked={retain} onChange={e=>keep(e.target.checked)}/> Retain unmatched feedback for optional interpretation</label></>}
      <label>Expected output<textarea required value={output} maxLength={1000} onChange={e=>setOutput(e.target.value)}/></label>
      {error && <p role="alert">{error}</p>}
      <Button type="submit">Save for review</Button>
    </form>
  </Dialog>
}
