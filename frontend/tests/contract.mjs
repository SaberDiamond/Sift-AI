// From frontend/: node tests/contract.mjs. FastAPI TestClient and isolated storage, no server.
import { spawn } from "node:child_process"
import { createInterface } from 'node:readline'
import assert from 'node:assert/strict'
import { readStory } from '../src/office/poll.ts'
import { cases, companies } from '../src/api/cases.ts'
import { backend } from '../src/api/workflow.ts'
const child=spawn(".venv/bin/python",["-B","-I","-c",`
import sys,os,json
def offline(event,args):
    if event in ('socket.connect','socket.bind','socket.sendto','socket.getaddrinfo') or (event=='open' and os.path.basename(str(args[0])).startswith('.env')):
        raise PermissionError('Offline only')
sys.addaudithook(offline)
sys.path.insert(0,os.getcwd())
from tests.test_discovery import DiscoveryTests,discovery_reply,QUESTION
from tests.test_milestone1 import PLAN
from tests.test_reasoning import strategy,candidate,response
t=DiscoveryTests()
t.setUp()
try:
    stream=PLAN['workstreams'][0]
    t.provider.generate.return_value=response(**(PLAN|{'workstreams':[stream,stream|{'title':'Calculation'},stream|{'title':'Unused'}]}))
    t.reply.side_effect=[discovery_reply([QUESTION]), discovery_reply(assumptions=['Current schedules apply.','The baseline is 10%.']),strategy(candidate('Pilot','t1.source0')),discovery_reply()]
    for line in sys.stdin:
        r=t.client.request(**json.loads(line))
        print(json.dumps([r.status_code,r.json() if r.content else None]),flush=True)
finally:
    t.doCleanups()
`],{cwd:'..',env:{PATH:'/usr/bin:/bin',TMPDIR:process.cwd()},stdio:['pipe','pipe','inherit']})
const reader=createInterface({input:child.stdout})[Symbol.asyncIterator]()
globalThis.fetch=async(url,{method,headers,body})=>{
  child.stdin.write(JSON.stringify({method,url,headers,content:body instanceof Blob?await body.text():body})+'\n')
  const [status,result]=JSON.parse((await reader.next()).value)
  return status===204?new Response(null,{status}):Response.json(result,{status})
}
try{
  assert.equal((await cases.list()).length,0)
  const key=crypto.randomUUID(), text='Reduce missed starts for the fictional staff team.'
  const c=await cases.create(text,key)
  assert.equal(c.status,'clarifying')
  assert.equal((await cases.create(text,key)).case_id,c.case_id)
  const a=await cases.answer(c,'Night shift')
  assert.equal(a.requires_numerical_review,true)
  await assert.rejects(cases.edit(c,c.brief),e=>e.status===409)
  const b=await cases.edit(a,{...a.brief,problem:'Missed starts for night shifts',assumptions:['Consider 10% only as a scenario.']})
  assert.equal(b.requires_numerical_review,true)
  assert.equal((await cases.approve(b,true,true)).status,'approved')
  const reopened=await cases.open(c.case_id)
  assert.equal(reopened.version,4)
  assert.deepEqual(reopened.conversation.map(t=>t.kind),['description','answer','correction','approval'])
  assert.equal(reopened.conversation[0].text,text)
  assert.deepEqual(reopened.conversation[0].questions,c.questions)
  assert.equal(reopened.conversation[1].text,'Night shift')
  assert.equal(reopened.questions.length,0)
  assert.equal((await cases.list())[0].status,'approved')
  assert.equal((await cases.activity(c.case_id)).pending.length,0)
  console.log('FastAPI contract passed: create, replay, answer, numerical flag, stale edit 409, correction, approval, reopen, case list, activity.')
  await backend.save('consultant',{methodology:'RICE'})
  assert.equal((await backend.preferences()).consultant.methodology,'RICE')
  await backend.save('consultant',{})
  assert.equal((await backend.preferences()).consultant.methodology,undefined)
  const {workspace_id:id}=await backend.createSpace()
  const f=new File(['Night shifts reported 18 missed starts.'],'Pilot notes.txt')
  assert.equal((await backend.upload(id,f)).index_hit,false)
  assert.equal((await backend.upload(id,f)).index_hit,true)
  assert.equal((await backend.stats(id)).documents.length,1)
  let w=await backend.start(await cases.open(c.case_id),id)
  const office=()=>readStory(c.case_id,new AbortController().signal)
  assert.equal((await office()).cast.consultant,'Briefing')
  const first=w
  assert.equal(w.tasks.length,3)
  assert.equal((await backend.plan(c.case_id)).plan.workstreams.length,3)
  w=await backend.review(w,'t1',{action:'revise',document:{capability:'document',query:'shifts',metric:'Missed starts',limit:2}})
  await assert.rejects(backend.review(first,'t1',{action:'approve'}),e=>e.status===409)
  assert.equal(w.tasks[0].approved,false)
  assert.equal((await office()).cast.document,'Proposed')
  w=await backend.review(w,'t1',{action:'approve'})
  w=await backend.review(w,'t2',{action:'revise',calculation:{capability:'data',operation:'ratio',inputs:[{task_id:'t1'},2]}})
  w=await backend.review(w,'t2',{action:'approve'})
  assert.equal(w.tasks[0].result,null)
  assert.equal((await office()).cast.data,'Waiting')
  w=await backend.review(w,'t3',{action:'reject'})
  assert.equal(w.status,'awaiting_verification')
  await assert.rejects(backend.review(w,'t1',{action:'verify',number:'19',source_index:0}),e=>e.status===409)
  w=await backend.review(w,'t1',{action:'verify',number:'18',source_index:0})
  const wid=w.workflow_id
  assert.equal((await backend.workflow(wid)).status,'finished')
  assert.equal(w.tasks[1].value,9)
  assert.equal((await office()).cast.data,'Completed')
  assert.equal((await office()).ready,false)
  assert.equal(w.tasks[2].status,'rejected')
  const pool=await backend.evidence(wid)
  assert.equal(pool.evidence['t1.value'].kind,'verified_number')
  assert.equal(pool.evidence['t2.value'].qualified,true)
  assert.match(pool.evidence['t2.value'].inputs[1],/^assumed /)
  const option={option_id:'test',title:'Pilot',impact_estimate:3,feasibility_estimate:4,trade_off:'Staff time',support:[],counterevidence:[]}
  assert.equal((await backend.compare(w,[option])).outcome,'insufficient_evidence')
  const mixed=await backend.compare(w,[{...option,support:['t2.value']}])
  assert.equal(mixed.outcome,'conditional')
  assert.match(mixed.recommendations[0].reason,/assumed calculation inputs/)
  const reasoning=await backend.reason(w,[],false)
  assert.equal(reasoning.brief.recommendations[0].option.support[0],'t1.source0')
  assert.equal((await backend.decisions(wid)).length,3)
  assert.equal((await office()).ready,true)
  console.log('Office projections passed against FastAPI approval, completion and decision history.')
  await backend.remove(id,f.name)
  assert.equal((await backend.stats(id)).documents.length,0)
  await assert.rejects(backend.workflow(wid),e=>e.status===409)
  await assert.rejects(office(),e=>e.status===409)
  console.log('Preferences, index reuse, reviews, verification, evidence, decisions and revision guards passed.')
  const profile=await companies.create({name:'North',industry:'Retail',notes:'Context only'})
  const linked=await cases.create(text,crypto.randomUUID(),profile)
  assert.equal(linked.company.name,'North')
  assert.equal((await cases.list()).find(x=>x.case_id===linked.case_id).company_id,profile.company_id)
  const updated=await companies.update(profile,{name:'South'},profile.workspace_id)
  assert.equal((await companies.get(profile.company_id)).version,2)
  await assert.rejects(companies.remove(profile),e=>e.status===409)
  await companies.remove(updated)
  assert.deepEqual(await companies.list(),[])
  assert.deepEqual((await cases.open(linked.case_id)).company,profile)
  console.log('Company association, updates, stale deletion and retained case snapshot passed.')
}finally{child.stdin.end()}
