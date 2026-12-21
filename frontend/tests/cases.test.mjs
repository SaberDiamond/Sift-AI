import test from 'node:test'
import assert from 'node:assert/strict'
import {cases, submission, canApprove, RequestError} from '../src/api/cases.ts'

const c={case_id:'test', version:4, status:'clarifying', questions:[{question:'When?',fallback:'Anytime'}],
  brief:{assumptions:[],strategy:{general:{methodology:'RICE'}}},requires_numerical_review:true}
function network(t, data=c, status=200){
  const calls=[]
  t.mock.method(globalThis,'fetch',async(url,init)=>{
    calls.push({url,method:init.method,headers:init.headers,body:init.body&&JSON.parse(init.body)})
    return Response.json(data,{status})
  })
  return calls
}

test('an interrupted creation reuses its key only for identical submissions',async t=>{
  const calls=network(t)
  const map=new Map()
  const storage={getItem:k=>map.get(k),setItem:(k,v)=>map.set(k,v),removeItem:k=>map.delete(k)}
  const text='A fictional product description'
  const first=await submission(text,storage)
  assert.equal(first.key,(await submission(text+' ',storage)).key)
  assert.notEqual(first.key,(await submission(text+' changed',storage)).key)
  assert.ok(!JSON.stringify([...map]).includes(text))
  await cases.create(text,first.key)
  assert.equal(calls[0].headers['Idempotency-Key'],first.key)
  assert.deepEqual(calls[0].body,{case:text})
  first.complete()
  assert.notEqual(first.key,(await submission(text,storage)).key)
})

test('recovery reads cases, current state and interrupted activity without replay',async t=>{
  const calls=network(t,{pending:[{status:'interrupted'}]})
  await cases.list()
  await cases.open(c.case_id)
  const timeline=await cases.activity(c.case_id)
  assert.equal(timeline.pending[0].status,'interrupted')
  assert.deepEqual(calls.map(r=>r.url),['/api/cases','/api/cases/test','/api/cases/test/activity'])
  assert.ok(calls.every(r=>r.method==='GET'&&!r.body))
})

test('clarification and full brief corrections carry the reviewed version',async t=>{
  const calls=network(t)
  await cases.answer(c,'  Evening shifts  ')
  await cases.edit(c,c.brief)
  assert.deepEqual(calls.map(r=>[r.method,r.url,r.body]),[
    ['POST','/api/cases/test/answers',{version:4,answer:'Evening shifts'}],
    ['PUT','/api/cases/test/brief',{version:4,brief:c.brief}],
  ])
})

test('each outstanding review is mandatory and frozen briefs cannot be approved again',async t=>{
  const calls=network(t)
  for(const [a,n] of [[true,false],[false,true],[false,false]])assert.throws(()=>cases.approve(c,a,n))
  assert.equal(canApprove({...c,status:'approved'},true,true),false)
  assert.equal(canApprove({...c,questions:[],brief:{assumptions:['Unknown']}},false,true),false)
  assert.equal(canApprove({...c,questions:[],requires_numerical_review:false},false,false),true)
  assert.equal(calls.length,0)
  await cases.approve(c,true,true)
  assert.equal(calls.length,1)
  assert.equal(calls[0].url,'/api/cases/test/approve')
  assert.deepEqual(calls[0].body,{version:4,approve:true,accept_assumptions:true,confirm_numerical_review:true})
})

for(const [status,code,match] of [[409,'conflict',/Reload/],[409,'numerical_review_required',/flagged/],
  [422,'bad_request',/required/],[502,'invalid_output',/valid response/],[503,'unavailable',/configuration/]]){
  test('safe error and no replay for '+status+' '+code,async t=>{
    const calls=network(t,{error:code,detail:'sensitive marker'},status)
    await assert.rejects(cases.answer(c,'Example'),e=>e instanceof RequestError && e.status===status &&
      match.test(e.message) && !e.message.includes('sensitive marker'))
    assert.equal(calls.length,1)
  })
}
test('network failure hides transport details',async t=>{
  t.mock.method(globalThis,'fetch',async()=>{throw new Error('private')})
  await assert.rejects(cases.list(),e=>e.status===0 && !e.message.includes('private'))
})
