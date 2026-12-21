import test from 'node:test'
import assert from 'node:assert/strict'
import {backend,finalReview,needsTransfer} from '../src/api/workflow.ts'
import {RequestError} from '../src/api/cases.ts'

function mock(t,status=200,result={}){
  const calls=[]
  t.mock.method(globalThis,'fetch',async(path,{method,body})=>{
    calls.push({path,method,body:typeof body==='string'?JSON.parse(body):body})
    return method==='DELETE'?new Response(null,{status:204}):Response.json(result,{status})
  })
  return calls
}
const c={case_id:'abc',version:3,status:'approved'}
const w={workflow_id:'wf',version:8,status:'awaiting_review',tasks:[
  {task_id:'t1',approved:true,status:'approved',document:{}},
  {task_id:'t2',status:'proposed'},
]}
test('planning requires the approved version and workspace and sends no case text',async t=>{
  const calls=mock(t)
  assert.throws(()=>backend.start({...c,status:'review'},'x'))
  await backend.start(c,'x')
  assert.deepEqual(calls,[{method:'POST',path:'/api/workflows?workspace_id=x',body:{case_id:'abc',version:3}}])
})
test('reopen saved work and history with GET only',async t=>{
  const calls=mock(t)
  await backend.plan('abc')
  await backend.workflow('wf')
  await backend.evidence('wf')
  await backend.decisions('wf')
  assert.deepEqual(calls.map(c=>c.path),['/api/cases/abc/plan','/api/workflows/wf','/api/workflows/wf/evidence','/api/workflows/wf/decisions'])
  assert.ok(calls.every(c=>c.method==='GET' && !c.body))
})
test('revision remains separate from review, including the final rejection',async t=>{
  const calls=mock(t)
  const r={action:'revise',expected_output:'Compute ratio',calculation:{capability:'data',operation:'ratio',inputs:[{task_id:'t1'},2]}}
  await backend.review(w,'t2',r)
  assert.deepEqual(calls,[{method:'POST',path:'/api/workflows/wf/review',body:{...r,task_id:'t2',version:8}}])
  assert.equal(finalReview(w,r),false)
  assert.equal(finalReview(w,{action:'reject'}),true)
  assert.equal(finalReview(w,{action:'approve'}),true)
})
test('verification preserves the exact numerical string and selected source',async t=>{
  const calls=mock(t)
  await backend.review(w,'t1',{action:'verify',source_index:1,number:'12.50'})
  assert.deepEqual(calls[0].body,{version:8,task_id:'t1',action:'verify',source_index:1,number:'12.50'})
})
test('HTTP 409 review conflict is surfaced once and raw output stays private',async t=>{
  const calls=mock(t,409,{detail:'private message'})
  await assert.rejects(backend.review(w,'t2',{action:'approve'}),e=>e instanceof RequestError && e.status===409 && !e.message.includes('private'))
  assert.equal(calls.length,1)
})
test('feedback requires separate transfer permission even without specialist calls',async t=>{
  const calls=mock(t)
  const complete={...w,tasks:[{task_id:'t1',insights:{},approved:true,status:'completed'}]}
  assert.equal(needsTransfer(complete),true)
  assert.throws(()=>backend.reason(complete,[],false))
  assert.throws(()=>backend.reason(complete,['a','b','c','d'],true))
  await backend.reason(complete,['t1'],true)
  assert.deepEqual(calls,[{method:'POST',path:'/api/workflows/wf/reason',body:{
    version:8,approve_evidence_synthesis:true,specialist_tasks:['t1'],allow_feedback_transfer:true}}])
})
test('failed synthesis does not trigger fallback requests',async t=>{
  const calls=mock(t,502)
  await assert.rejects(backend.reason(w,[],false),RequestError)
  assert.equal(calls.length,1)
})
test('local comparison sends only options and workflow version',async t=>{
  const calls=mock(t)
  const options=[{option_id:'pilot',support:['t1.source0'],counterevidence:[]}]
  await backend.compare(w,options)
  assert.deepEqual(calls,[{method:'POST',path:'/api/workflows/wf/brief',body:{version:8,options}}])
})
test('workspace uses raw document bytes, encoded names and 204 deletion',async t=>{
  const calls=mock(t)
  const file=new File(['Sample'], 'Pilot notes.md')
  await backend.createSpace()
  await backend.stats('space')
  await backend.upload('space',file)
  await backend.remove('space',file.name)
  assert.equal(calls[2].body,file)
  assert.equal(calls[2].path,'/api/workspaces/space/documents/Pilot%20notes.md')
  assert.equal(calls[3].path,calls[2].path)
  assert.deepEqual(calls.map(c=>c.method),['POST','GET','PUT','DELETE'])
})
test('preference save and reset are scoped to the selected agent',async t=>{
  const calls=mock(t)
  await backend.preferences()
  await backend.save('consultant',{methodology:'RICE'})
  await backend.save('consultant',{})
  assert.deepEqual(calls.slice(1).map(c=>c.body),[{methodology:'RICE'},{}])
  assert.ok(calls.slice(1).every(c=>c.method==='PUT' && c.path==='/api/preferences/consultant'))
})
