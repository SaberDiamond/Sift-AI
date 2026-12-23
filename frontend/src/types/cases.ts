export type Agent = 'consultant' | 'research' | 'customer_insights' | 'data' | 'document'
export type Preferences = Partial<Record<'methodology'|'response_style'|'strategic_priority'|'instructions', string>>
export interface Brief {
  problem: string
  primary_objective: string
  secondary_objectives: string[]
  constraints: string[]
  success_criteria: string[]
  available_evidence: string[]
  missing_evidence: string[]
  assumptions: string[]
  strategy: Record<Agent|'general', Preferences>
}
interface Identity {
  case_id: string
  version: number
  status: 'clarifying'|'review'|'approved'
}
export interface Background {
  name:string
  industry:string
  product:string
  target_customers:string
  business_model:string
  strategic_priorities:string
  notes:string
}
export interface Company extends Background {
  company_id:string
  version:number
  workspace_id:string
}
export interface Summary extends Identity {
  company_id?:string|null
  company_name?:string|null
  company_version?:number|null
  title: string
  created_at: string
  updated_at: string
  has_plan: boolean
  has_pending: boolean
  interrupted: boolean
  workspace_id: string|null
  workflow_id: string|null
  workflow_status: string|null
  workflow_version: number|null
  decision_id: string|null
}
export interface CaseView extends Identity {
  attachment_workspace?:string
  conversation?: {
    sources?:{document:string;page?:number;chunk_id:string;sha256:string;simulated:boolean}[]
    version:number
    kind:'description'|'answer'|'correction'|'approval'
    text?:string
    questions:{question:string;fallback:string}[]
  }[]
  company?:Company
  brief: Brief
  questions: {question: string; fallback: string}[]
  review_flags: {field: string; reason: string; action:'review'|'removed'}[]
  requires_numerical_review: boolean
  usage: {input_tokens?:number; output_tokens?:number; total_tokens?:number}
  effective_preferences: Record<Agent, Record<string, Preferences>>
}
export interface Activity {
  case_id: string
  workflow_id: string|null
  events: {
    id:number; version?:number; stage:string; created_at:string; agent?:Agent|'review_only'; outcome?:string
    duration_ms?:number; task_id?:string; action?:string; model_calls?:number; tool_invocations?:number
    cache_hit?:boolean; error?:string; usage?:CaseView['usage']; estimated_cost_usd?:number
    validation_reason?:string; validation_path?:string; provider_category?:string; provider_http_status?:number
  }[]
  pending: {stage:string; started_at:string; status:'pending'|'interrupted'}[]
}
