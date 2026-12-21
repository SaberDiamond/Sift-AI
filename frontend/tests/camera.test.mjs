import test from 'node:test'
import assert from 'node:assert/strict'
import {shot,rotate,pan,zoom,views,approach,framing,dragged} from '../src/office/camera.ts'
import {team} from '../src/office/team.ts'

test('overview reproduces the original camera and every preset settles without overshoot',()=>{
  const home=shot('overview',980)
  assert.equal(home.y+20*Math.tan(home.pitch),14.2)
  assert.equal(home.zoom,1)
  assert.deepEqual(Object.keys(views),['overview','meeting','stations','lounge'])
  const p={...home}
  for(const name of ['meeting','stations','lounge','overview']){
    const next=shot(name,980)
    for(let i=0;i<90;i++){
      const before=Math.abs(p.zoom-next.zoom)
      approach(p,next,1/60,false)
      assert.ok(Math.abs(p.zoom-next.zoom)<=before)
    }
    assert.deepEqual(p,next)
  }
  assert.deepEqual(p,home)
})

test('all five focus targets center on agent positions and reserve desktop panel space',()=>{
  for(const m of team)for(const width of [358,745,1024,1570]){
    const p=shot(m.id,width)
    const {x,z}=framing(p,width<745?1.05:1.675)
    assert.deepEqual([x,z],[m.x,m.z])
    assert.equal(p.shift>0,width>=745)
    assert.ok(p.zoom>2)
    const current=shot('overview',width)
    assert.equal(approach(current,p,0,true),false)
    assert.deepEqual(current,p)
  }
})

test('extreme gestures remain bounded and cannot mutate the overview preset',()=>{
  const p=shot('overview',980)
  rotate(p,1e6,-1e6);zoom(p,1000);pan(p,1e6,0)
  assert.deepEqual([p.pitch,p.yaw,p.zoom,p.x],[.39,-.48,3.6,-5.9])
  rotate(p,-1e6,1e6);zoom(p,0);pan(p,-1e6,0)
  assert.deepEqual([p.pitch,p.yaw,p.zoom,p.x],[.88,.48,1,5.9])
  assert.ok(framing(p,1.675).x<3)
  assert.equal(shot('overview',980).yaw,0)
})

test('tap tolerance excludes drags and two-pointer gestures',()=>{
  assert.equal(dragged(3,1),false)
  assert.equal(dragged(6,1),true)
  assert.equal(dragged(0,2),true)
})
