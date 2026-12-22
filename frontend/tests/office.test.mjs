import test from 'node:test'
import assert from 'node:assert/strict'
import {Box3,MeshBasicMaterial,Vector3} from 'three'
import {team} from '../src/office/team.ts'
import {Studio} from '../src/office/studio.ts'
import {idleGesture,makeRobot} from '../src/office/robots.ts'
import {makeRoom} from '../src/office/room.ts'
import {furnishings} from '../src/office/furniture.ts'
import {roles} from '../src/types/workflow.ts'

// Exercise real geometry in Node. Only canvas texture painting needs a browser.
class HeadlessStudio extends Studio {
  art(key){
    if(!this.colors.has(key))this.colors.set(key,new MeshBasicMaterial({transparent:true}))
    return this.colors.get(key)
  }
}

test('all five agents have roles, distinct colors and fixed floor positions during idle motion',t=>{
  const studio=new HeadlessStudio()
  t.after(()=>studio.dispose())
  assert.equal(new Set(team.map(a=>a.color)).size,5)
  assert.deepEqual(team.map(a=>a.id).sort(),['consultant','customer_insights','data','document','research'])
  for(const member of team){
    assert.ok(roles[member.id][1])
    const {root,pose}=makeRobot(studio,member)
    const start=root.position.clone()
    for(const time of [0,2.4,4.79,20]){
      pose(time,0)
      assert.ok(root.position.equals(start))
      const bounds=new Box3().setFromObject(root)
      assert.ok(bounds.min.y>=0 && bounds.max.y<4)
      assert.ok(bounds.max.x<8.9 && bounds.min.x> -8.9)
    }
  }
})

test('idle accents are staggered and never run in a case or reduced motion',t=>{
  const studio=new HeadlessStudio()
  t.after(()=>studio.dispose())
  const active=new Set()
  for(let i=0;i<420;i++){
    const actors=team.filter(m=>idleGesture(m.id,i/10)>0)
    assert.ok(actors.length<=1)
    actors.forEach(m=>active.add(m.id))
  }
  assert.equal(active.size,5)
  for(const m of team){
    const bot=makeRobot(studio,m)
    for(const [rest,still] of [[true,false],[true,true],[false,false]]){
      bot.pose(6,0,0,0,0,0,0,0,0,0,rest,still)
      assert.equal(bot.letters.visible,rest&&!still&&m.id==='document')
      assert.equal(bot.coffee.visible,rest&&m.id==='research')
      assert.equal(bot.prop.visible,m.id!=='consultant'&&!bot.coffee.visible)
    }
  }
})

test('handheld tools follow the palm through walking, sitting, waving and working',t=>{
  const studio=new HeadlessStudio()
  t.after(()=>studio.dispose())
  for(const member of team.slice(1)){
    const bot=makeRobot(studio,member)
    const palm=bot.wrist.parent.children.find(c=>c.isMesh&&c.position.y===-.49)
    for(const [walk,work,wave,sit] of [[1,0,0,0],[0,0,0,1],[0,0,1,0],[0,1,0,0]]){
      for(let i=0;i<32;i++){
        bot.pose(i/4,1,walk,i/4,work,0,wave,sit)
        const hand=palm.getWorldPosition(new Vector3())
        assert.ok(bot.prop.getWorldPosition(new Vector3()).distanceTo(hand)<1e-6)
        assert.ok(bot.prop.children[0].getWorldPosition(new Vector3()).distanceTo(hand)<.36)
      }
    }
  }
})

test('stationary meshes batch without moving the meeting area and release resources',()=>{
  const s=new HeadlessStudio()
  const room=makeRoom(s)
  const table=furnishings(s).meeting()
  const before=new Box3().setFromObject(table)
  s.batch(table)
  const after=new Box3().setFromObject(table)
  const center=box=>box.getCenter(new Vector3())
  assert.ok(center(before).distanceTo(center(after))<.01)
  let batches=0,disposed=0
  room.traverse(m=>{
    if(m.isInstancedMesh){
      batches++
      m.addEventListener('dispose',()=>disposed++)
    }
  })
  assert.ok(batches>0)
  s.dispose()
  assert.equal(disposed,batches)
})
