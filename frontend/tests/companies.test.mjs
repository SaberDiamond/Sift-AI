import test from 'node:test'
import assert from 'node:assert/strict'
import {cases, companies, submission} from '../src/api/cases.ts'

const profile={name:'North',company_id:crypto.randomUUID(),version:2,notes:'Private context'}

test('discovery sends a versioned reference only and standalone cases omit it', async t=>{
  const fetch=t.mock.method(globalThis,'fetch',async()=>Response.json({}))
  await cases.create(' Evaluate shifts ', 'first', profile)
  await cases.create('Evaluate shifts','second')
  const [linked,standalone]=fetch.mock.calls.map(call=>JSON.parse(call.arguments[1].body))
  assert.deepEqual(linked,{case:'Evaluate shifts',company:{company_id:profile.company_id,version:2,approve_background_transfer:true}})
  assert.deepEqual(standalone,{case:'Evaluate shifts'})
})

test('retry keys distinguish company versions without storing raw context', async()=>{
  const map=new Map()
  const storage={getItem:k=>map.get(k),setItem:(k,v)=>map.set(k,v)}
  const key=async p=>(await submission('Private question',storage,p)).key
  const first=await key(profile)
  assert.equal(first,await key(profile))
  assert.notEqual(first,await key({...profile,version:3}))
  assert.notEqual(first,await key(undefined))
  assert.doesNotMatch(JSON.stringify([...map]),/Private/)
})

test('profile deletion sends the version and sanitizes conflict details',async t=>{
  const fetch=t.mock.method(globalThis,'fetch',async()=>Response.json({detail:profile.notes},{status:409}))
  await assert.rejects(companies.remove(profile),e=>e.status===409 && !e.message.includes(profile.notes))
  const [url,options]=fetch.mock.calls[0].arguments
  assert.equal(url,'/api/companies/'+profile.company_id+'?version=2')
  assert.equal(options.method,'DELETE')
})
