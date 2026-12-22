import test from 'node:test'
import assert from 'node:assert/strict'
import {shot,height} from '../src/office/camera.ts'
import {team} from '../src/office/team.ts'
import {demo,demoClock,durations} from '../src/office/demo.ts'
import {mover,seat,tableZ} from '../src/office/movement.ts'

test('phone workstation preset leaves room for each robot and its accessories',()=>{
  const p=shot('stations',358)
  for(const m of team.slice(1)){
    const lateral=m.x*Math.cos(p.yaw)-(m.z-p.z)*Math.sin(p.yaw)
    assert.ok(Math.abs(lateral)+.94<height/(2*.95*p.zoom))
  }
})

test('specialists face inward in distinct chairs and stand without starting work',()=>{
  const chairs=new Set()
  for(const member of team.slice(1)){
    const chair=seat(member)
    chairs.add([chair.x,chair.z].join())
    const advance=mover(member)
    const p=advance('a','Proposed',0,false,false)
    assert.equal(p.sit,1)
    assert.ok(Math.hypot(chair.x-p.x,chair.z-p.z)<.13)
    assert.ok(Math.sin(p.yaw)*p.x+Math.cos(p.yaw)*(p.z-tableZ)<-3.3)
    const rising=advance('a','Waiting',.05,false,false)
    assert.ok(rising.sit>0&&rising.sit<1)
    for(let i=0;i<25;i++){
      const q=advance('a','Waiting',.04,false,false)
      assert.equal(q.work,0)
      if(i===24)assert.equal(q.sit,0)
    }
  }
  assert.equal(chairs.size,4)
})

test('briefing, simultaneous desk gestures, staggered reports and final presentation',()=>{
  const moves=team.map(mover)
  const frames=demo.map(({cast},scene)=>{
    let poses
    for(let ms=0;ms<durations[scene];ms+=40){
      poses=team.map((m,i)=>moves[i]('demo',cast[m.id],.04,false,false))
      assert.equal(poses[0].sit,0)
      poses.forEach((p,i)=>{
        for(const q of poses.slice(0,i))assert.ok(Math.hypot(p.x-q.x,p.z-q.z)>1.5)
      })
    }
    return Object.fromEntries(team.map((m,i)=>[m.id,poses[i]]))
  })
  for(const i of [1,8,9]){
    assert.ok(frames[i].consultant.present>.99)
    for(const m of team.slice(1))assert.equal(frames[i][m.id].sit,1)
  }
  assert.equal(frames[3].data.work,0)
  for(const {cast} of demo)assert.ok(Object.values(cast).filter(m=>m==='Working').length<=2)
  assert.equal(frames[3].customer_insights.work,0)
  assert.ok(frames[4].customer_insights.work>.99)
  assert.equal(frames[4].data.work,0)
  for(const id of ['research','document'])assert.ok(frames[3][id].work>.99)
  assert.equal(frames[4].document.report,true)
  assert.equal(frames[5].document.sit,1)
  assert.equal(frames[5].research.report,true)
  assert.ok(frames[5].data.work>.99&&frames[5].customer_insights.work>.99)
  assert.equal(frames[6].customer_insights.report,true)
  assert.ok(frames[6].data.work>.99)
})

test('pause freezes poses, reduced motion snaps and switching cases clears delivery',()=>{
  const move=mover(team[1])
  move('a','Working',0,false,false)
  let p
  for(let i=0;i<40;i++)p=move('a','Completed',.04,false,false)
  assert.ok(p.report&&p.walk>0)
  assert.deepEqual(move('a','Completed',0,false,false),p)
  const restored=move('b','Completed',.04,false,false)
  assert.equal(restored.report,false)
  assert.equal(restored.sit,1)
  assert.equal(restored.walk,0)
  const desk=move('b','Working',0,true,false)
  assert.equal(desk.work,1)
  assert.equal(desk.walk,0)
  assert.equal(move('b','Completed',0,true,false).report,false)
})

test('pause and hidden tab retain remaining time, restart resets the timeline',t=>{
  t.mock.timers.enable({apis:['Date','setTimeout'],now:1})
  const clock=demoClock()
  let count=0
  const next=()=>count++
  const pause=clock(0,0,next)
  t.mock.timers.tick(1600)
  pause()
  t.mock.timers.tick(20000)
  assert.equal(count,0)
  const stop=clock(0,0,next)
  t.mock.timers.tick(durations[0]-1601)
  assert.equal(count,0)
  t.mock.timers.tick(1)
  assert.equal(count,1)
  stop()
  clock(0,1,next)
  t.mock.timers.tick(durations[0]-1)
  assert.equal(count,1)
  t.mock.timers.tick(1)
  assert.equal(count,2)
})
