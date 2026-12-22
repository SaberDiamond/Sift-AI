import test from 'node:test'
import assert from 'node:assert/strict'
import {adapt,destination,finding} from '../src/office/activity.ts'
import {subscribe,readStory} from '../src/office/poll.ts'
import {demo} from '../src/office/demo.ts'
import {mover,mark} from '../src/office/movement.ts'
import {team} from '../src/office/team.ts'

const c={case_id:'one',workflow_id:'flow',status:'approved'}
const a={...c,pending:[],events:[]}
const task=(capability,status)=>({task_id:capability,capability,status,approved:!['proposed','rejected'].includes(status)})
const w={...c,status:'finished',tasks:[task('research','completed'),task('customer_insights','completed')]}
const pending=stage=>({stage,status:'pending',started_at:'01'})
test('brief and plan alone never dispatch specialists',()=>{
  const initial={...c,workflow_id:null,has_plan:true}
  assert.equal(adapt(initial,{...a,workflow_id:null}).cast.data,'Idle')
  const s=adapt(c,a,{...w,status:'awaiting_review',tasks:[task('document','proposed'),task('data','approved'),task('research','rejected')]})
  assert.equal(s.cast.document,'Proposed')
  assert.equal(s.cast.data,'Waiting')
  assert.equal(s.cast.research,'Rejected')
  assert.match(destination(s,'document'),/view=plan/)
})
test('only the current review start counts, interruptions and terminal tasks override',()=>{
  const event={stage:'execution',outcome:'started',task_id:'data',agent:'data',created_at:'02',id:1}
  const review={...a,pending:[pending('review')],events:[event]}
  assert.equal(adapt(c,review).cast.data,'Working')
  assert.notEqual(adapt(c,{...review,events:[{...event,created_at:'00'}]}).cast.data,'Working')
  assert.equal(adapt({...c,interrupted:true},review).stage,'Workflow interrupted')
  const interrupted=adapt(c,{...review,pending:[{...pending('review'),status:'interrupted'}]})
  assert.equal(interrupted.cast.data,'Interrupted')
  const failed=adapt(c,a,{...w,tasks:[task('data','failed')]})
  assert.equal(failed.cast.data,'Failed')
  assert.match(destination(failed,'data'),/view=activity/)
  assert.equal(finding({...task('data','completed'),value:0}),'0')
})
test('per-task events distinguish simultaneous work, independent delivery, failure and interruption',()=>{
  const review={...a,pending:[pending('review')],events:[]}
  const emit=(agent,outcome)=>review.events.push({id:review.events.length+1,created_at:'02',
    stage:'execution',agent,task_id:agent,outcome})
  for(const role of ['research','customer_insights','data'])emit(role,'waiting')
  emit('research','started')
  emit('customer_insights','started')
  const active=adapt(c,review).cast
  assert.equal(active.research,'Working')
  assert.equal(active.customer_insights,'Working')
  assert.equal(active.data,'Waiting')
  const recovery=adapt({...c,interrupted:true},review).cast
  assert.equal(recovery.research,'Interrupted')
  assert.equal(recovery.customer_insights,'Interrupted')
  emit('research','completed')
  assert.equal(adapt(c,review).cast.research,'Completed')
  assert.equal(adapt(c,review).cast.customer_insights,'Working')
  emit('customer_insights','failed')
  assert.equal(adapt(c,review).cast.customer_insights,'Failed')
  assert.ok(!Object.values(adapt(c,review).cast).includes('Working'))
})
test('independent pending reasoning calls, synthesis and fresh saved decisions',()=>{
  const s=adapt(c,{...a,pending:[pending('research'),pending('customer_insights')]},w)
  assert.equal(s.cast.research,'Working')
  assert.equal(s.cast.customer_insights,'Working')
  assert.equal(adapt(c,{...a,pending:[pending('consultant')]},w).cast.consultant,'Synthesizing')
  const saved={decision_id:'d',result:{},stale:false}
  for(const item of [saved,{...saved,stale:true},{...saved,result:null}]){
    const current=adapt({...c,decision_id:'d'},a,w,[item])
    assert.equal(current.ready,item===saved)
    if(current.ready)assert.match(destination(current),/view=decisions/)
  }
  assert.equal(adapt(c,{...a,case_id:'other'},w).cast.data,'Unknown')
})
test('polls deduplicate, abort and cannot publish after cleanup',async t=>{
  t.mock.timers.enable({apis:['setTimeout']})
  let calls=0,updates=0
  const stop=subscribe('one',()=>updates++,async()=>{calls++;return adapt(c,a,w)})
  const flush=()=>new Promise(r=>setImmediate(r))
  await flush();t.mock.timers.tick(5000);await flush()
  assert.equal(calls,2);assert.equal(updates,1)
  stop();t.mock.timers.tick(9999);await flush()
  assert.equal(calls,2)
  let signal
  const cancel=subscribe('two',()=>updates++,async(_,s)=>{signal=s;return adapt(c,a,w)})
  cancel();await flush()
  assert.ok(signal.aborted);assert.equal(updates,1)
})
test('office reads use GET only and demo frames contain no real data or API work',async t=>{
  const calls=t.mock.method(globalThis,'fetch',async(url,opt)=>{
    assert.equal(opt.method,'GET')
    return Response.json(url==='/api/cases'?[c]:url.endsWith('/activity')?a:w)
  })
  await readStory('one',new AbortController().signal)
  assert.equal(calls.mock.calls.length,3)
  for(const frame of demo){
    assert.equal(frame.key,'demo')
    assert.deepEqual([...frame.tasks,...frame.events],[])
  }
  assert.equal(calls.mock.calls.length,3)
})
test('walks stay in individual aisles, settle, and do not replay delivery on restore',()=>{
  for(const member of team.slice(1)){
    const step=mover(member)
    assert.equal(step('saved','Completed',.04,false,false).report,false)
    let walked=false
    for(const frame of demo){
      const mood=frame.cast[member.id]
      for(let i=0;i<100;i++){
        const p=step('demo',mood,.04,false,false)
        assert.ok(Math.sign(p.x)===Math.sign(member.x))
        assert.ok(member.z>0?p.z>2.1:p.z<.2)
        assert.ok(Math.hypot(p.x,p.z-1.13)>2.56)
        walked ||= p.walk>0
      }
    }
    assert.ok(walked)
    const p=step('demo','Working',0,true,false)
    assert.equal(p.walk,0)
    assert.equal(p.x,mark(member,'Working').x)
  }
})
