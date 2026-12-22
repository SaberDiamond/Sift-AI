import type {Activity, Brief, CaseView, Summary, Company, Background} from '../types/cases.ts'

export class RequestError extends Error {
  status: number
  constructor(status: number, code?: string) {
    const messages: Record<number,string> = {
      404: 'The requested item was not found. Check the selected case or workspace.',
      413: 'Documents must be at most 5 MiB.',
      409: code === 'numerical_review_required' ? 'Review the flagged figures before approving.'
        : 'The saved version changed or a request is unresolved. Reload before continuing.',
      422: 'Check the field lengths and required values before submitting.',
      502: 'The Consultant could not return a valid response. Check saved progress before trying again.',
      503: 'The backend is unavailable or needs configuration. Check saved progress.',
    }
    super(messages[status] ?? 'Could not reach Sift AI. Check the local backend and reload saved progress.')
    this.status = status
  }
}

export async function api<T>(path: string, method = 'GET', data?: unknown, key?: string, signal?:AbortSignal): Promise<T> {
  try {
    const response = await fetch('/api' + path, {
      method, signal, cache:'no-store', redirect:'error',
      headers: { ...(data && !(data instanceof Blob) ? {'Content-Type':'application/json'} : {}), ...(key ? {'Idempotency-Key':key} : {}) },
      body: data instanceof Blob ? data : data ? JSON.stringify(data) : undefined,
    })
    if (!response.ok) {
      const result = await response.json().catch(() => null)
      const safe = ['Workspace belongs to another company.', 'Company profile changed. Reload before continuing.',
        'Select the workspace from the company snapshot.', 'Start a linked company case to use this workspace.','Workspace changed. Start a new workflow for current evidence.',
        'Number must appear verbatim in the selected excerpt.', 'Approve dependencies first or revise the inputs.',
        'Missing eligible sources or explicit feedback transfer approval.', 'Workflow model changed. Start a new case.']
      const failure = new RequestError(response.status, result?.error)
      if (safe.includes(result?.detail)) failure.message = result.detail
      throw failure
    }
    return response.status===204 ? undefined as T : await response.json()
  } catch (error) {
    if (error instanceof RequestError) throw error
    throw new RequestError(0)
  }
}

function request<T>(path:string, method?:string, data?:unknown, key?:string) {
  return api<T>('/cases'+path, method, data, key)
}

const path = (id: string) => '/' + encodeURIComponent(id)
export const companies = {
  list:()=>api<Company[]>('/companies'),
  get:(id:string)=>api<Company>('/companies'+path(id)),
  create:(fields:Background,workspace_id?:string)=>api<Company>('/companies','POST',{...fields,workspace_id}),
  update:(c:Company,fields:Background,workspace_id:string)=>api<Company>('/companies'+path(c.company_id),
    'PUT',{...fields,workspace_id,version:c.version}),
  remove:(c:Company)=>api<void>('/companies'+path(c.company_id)+'?version='+c.version,'DELETE'),
}
export const cases = {
  list: () => request<Summary[]>(''),
  open: (id:string) => request<CaseView>(path(id)),
  activity: (id:string) => request<Activity>(path(id)+'/activity'),
  create: (description:string, key:string, profile?:Company) => request<CaseView>('', 'POST', {
    case:description.trim(), company:profile?{company_id:profile.company_id,version:profile.version,approve_background_transfer:true}:undefined,
  }, key),
  answer: (c:CaseView, answer:string) =>
    request<CaseView>(path(c.case_id)+'/answers','POST',{version:c.version,answer:answer.trim()}),
  edit: (c:CaseView, brief:Brief) =>
    request<CaseView>(path(c.case_id)+'/brief','PUT',{version:c.version,brief}),
  approve: (c:CaseView, assumptions:boolean, numbers:boolean) => {
    if (!canApprove(c, assumptions, numbers)) throw new Error('Review the outstanding items first.')
    return request<CaseView>(path(c.case_id)+'/approve','POST',{
      version:c.version, approve:true, accept_assumptions:assumptions, confirm_numerical_review:numbers,
    })
  },
}
export function needsAcceptance(c:CaseView) {
  return Boolean(c.questions.length || c.brief.assumptions.length)
}
export function canApprove(c:CaseView, assumptions:boolean, numbers:boolean) {
  return c.status !== 'approved' && (!needsAcceptance(c) || assumptions)
    && (!c.requires_numerical_review || numbers)
}

// Retain the retry key for the same submission across reloads without saving any case text.
export async function submission(description:string, storage: Storage, profile?:Company) {
  const bytes = new TextEncoder().encode(profile?JSON.stringify([profile.company_id,profile.version,description.trim()]):description.trim())
  const hash = new Uint8Array(await crypto.subtle.digest('SHA-256', bytes)).join('-')
  const slot = 'sift:create:' + hash
  const key = storage.getItem(slot) || crypto.randomUUID()
  storage.setItem(slot, key)
  return {key, complete: () => storage.removeItem(slot)}
}
