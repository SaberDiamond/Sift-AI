import type {Activity, Brief, CaseView, Summary, Company, Background} from '../types/cases.ts'

export class RequestError extends Error {
  status: number
  constructor(status: number, code?: string) {
    const messages: Record<number,string> = {
      403: 'Request blocked. Open Sift AI at the local address printed by the server.',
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

function discoveryMessage(result: {error?:string, provider_category?:string, validation_reason?:string} | null, creating:boolean) {
  if (result?.error === 'provider_error') {
    switch (result.provider_category) {
      case 'provider_unavailable':
        return 'Gemini was unavailable (503). ' + (creating ? 'No case was created.' : 'Your reply was not saved.') +
          ' Try again later. A new request may use quota.'
      case 'quota_or_rate_limit': return 'Gemini reported a rate or quota limit. Check your quota before retrying.'
      case 'schema_rejected':
      case 'schema_complexity': return 'Gemini rejected the discovery response schema. Check model compatibility before retrying.'
      default: return 'The Gemini request failed. Check the backend usage log before retrying.'
    }
  }
  if (result?.error === 'invalid_output') {
    return result.validation_reason === 'json_invalid'
      ? 'Gemini returned unreadable JSON. Discovery did not save this response.'
      : 'The Consultant could not return a valid response. Discovery did not save this response.'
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
      const discovery = method === 'POST' && (path === '/cases' || /^\/cases\/[^/]+\/answers$/.test(path))
      // Synthesis wraps the upstream failure in the final reasoning event.
      const last = result?.error === 'reasoning_failed' && Array.isArray(result.events)
        ? result.events.at(-1) : undefined
      const provider = result?.error === 'provider_error' ? result
        : last?.outcome === 'provider_error' ? last : undefined
      if (!discovery && provider &&
          (provider.provider_category === 'provider_unavailable' || provider.provider_http_status === 503)) {
        failure.message = 'Gemini was unavailable (503). Check saved progress before trying again later. A new request may use quota.'
      } else if (response.status === 502 && result?.error === 'provider_error' &&
          result?.provider_category === 'schema_complexity' && !discovery) {
        failure.message = 'Gemini rejected the response schema as too complex. Check Agent activity before retrying.'
      } else if (discovery && response.status === 502) {
        failure.message = discoveryMessage(result, path === '/cases') ?? failure.message
      } else if (path.startsWith('/intake/') && [
        'Invalid PDF','Encrypted or oversized PDF','File type mismatch','Expected UTF-8 text',
        'Name already used. Rename the new file.','No readable text. OCR is unavailable.',
        'Unable to extract document text','Use a plain PDF, TXT or Markdown filename','Too much extracted text',
      ].includes(result?.error)) failure.message=result.error
      else if (safe.includes(result?.detail)) failure.message = result.detail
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
export interface Manifest {
  workspace_id:string
  revision:number
  documents:{name:string;digest:string;chunks:number;indexed_at:string}[]
}
export type Transfer={revision:number;approve_excerpts:true}
const intakePath=(id:string,version?:number,name?:string)=>'/intake/'+encodeURIComponent(id)
  +(name?'/documents/'+encodeURIComponent(name):'')+(version?'?version='+version:'')
export const intake={
  list:(id:string,v?:number)=>api<Manifest|null>(intakePath(id,v)),
  upload:(id:string,v:number|undefined,f:File)=>api<{index_hit:boolean;manifest:Manifest}>(intakePath(id,v,f.name),'PUT',f),
}
export const cases = {
  list: () => request<Summary[]>(''),
  open: (id:string) => request<CaseView>(path(id)),
  activity: (id:string) => request<Activity>(path(id)+'/activity'),
  create: (description:string, key:string, profile?:Company,documents?:Transfer) => request<CaseView>('', 'POST', {
    documents,case:description.trim(), company:profile?{company_id:profile.company_id,version:profile.version,approve_background_transfer:true}:undefined,
  }, key),
  answer: (c:CaseView, answer:string,documents?:Transfer) =>
    request<CaseView>(path(c.case_id)+'/answers','POST',{version:c.version,answer:answer.trim(),documents}),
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
