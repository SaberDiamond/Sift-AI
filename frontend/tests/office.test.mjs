import test from 'node:test'
import assert from 'node:assert/strict'
import {Box3,MeshBasicMaterial,Vector3} from 'three'
import {team} from '../src/office/team.ts'
import {Studio} from '../src/office/studio.ts'
import {makeRobot} from '../src/office/robots.ts'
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
