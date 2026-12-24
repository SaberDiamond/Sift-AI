import type {Agent} from './cases'

export const roles:Record<Agent|string,[string,string]>={
  consultant:['Consultant','Clarifies objectives, proposes investigations and evaluates decisions.'],
  document:['Documents','Retrieves matching passages from the linked document index.'],
  customer_insights:['Customer Insights','Groups feedback into themes and identifies conflicting needs.'],
  data:['Data','Calculates results from reviewer inputs and verified values.'],
  research:['Research','Searches public sources for relevant evidence.'],
  review_only:['Unassigned','Assign a specialist before approval.'],
}
export const human=(s:string)=>s.replaceAll('_',' ')
export interface Proposal {
  plan:{summary:string; objectives:string[]; assumptions:string[]; clarifying_questions:string[]
    workstreams:{title:string; purpose:string; proposed_steps:string[]; expected_deliverable:string}[]
    risks:{description:string; mitigation:string}[]
    evidence_needs:{question:string;suggested_source:string;verification_method:string}[]
    next_steps:string[]}
}
export type RecordInput={record_id:string;kind:'survey'|'ticket'|'interview'|'review';origin:'direct'|'note'|'assumption'|'simulation';text:string}
export interface Assignments {
  calculation?:{capability:'data';operation:'sum'|'mean'|'multiply'|'subtract'|'expected_net_arr'|'ratio'|'roi_percent';inputs:(number|{task_id:string;component?:'build'|'value'})[]}
  research?:{capability:'research';query:string;source_limit:number;metric?:string;document_task?:string}
  document?:{capability:'document';query:string;limit:number;metric?:string;cost_feature?:string;arr_alternatives?:string[];customer_evidence?:boolean;refresh?:boolean;hybrid?:boolean}
  insights?:{capability:'customer_insights';dataset?:string;records:RecordInput[];document_task?:string;retain_unmatched:boolean}
}
export type Review = {action:'revise';expected_output:string} & Assignments |
  {action:'confirm_scenario';fingerprint:string} | {action:'approve'|'reject'|'decline'} | {action:'verify';number:string;source_index:number}
export interface Finding {
  simulated?:boolean
  document?:string;page?:number;chunk_id?:string;url?:string;title?:string;retrieved_at?:string;evidence:string
}
interface Theme {
  topic:string;record_count:number|null;mixed_signals:boolean
  evidence:{source:string;origin:string;reference:string;excerpt:string}[]
}
interface LaunchInputs {
  name:string; build:string; pilot:string; launch:string; hit:string; hit_arr:string; miss_arr:string
}
export interface Task extends Assignments {
  scenario_assumptions?:string
  scenario_table?:{rules_index?:number|null;reference:string;fingerprint:string;rows:LaunchInputs[]}
  comparison?:{inputs:LaunchInputs;expected_arr:string;expected_launch:string;expected_cost:string;
    net_arr_proxy:string;conditional_arr:string;pass_spend:string;sensitivity:string[]}[]
  build?:{number:string;source_index:number};amount_labels?:Record<string,string>[]
  simulated?:boolean;limitation?:string;figure_choices?:string[][]
  task_id:string; title:string; expected_output:string; dependencies:string[]
  status:'proposed'|'approved'|'rejected'|'failed'|'skipped'|'completed'
  approved:boolean; capability:Agent|'review_only'; duration_ms:number|null; tool_invocations:number
  cache_hit:boolean|null; model_calls:number;input_tokens:number;output_tokens:number
  value:number|null; verification:'pending'|'human_verified'|'declined'|null; source_index:number|null;error:string|null
  result?:{source_filter?:string|null;retrieval_mode?:string;fallback_reason?:string;embedding_requests?:number;findings?:Finding[];summary?:string;themes?:Theme[];simulated_themes?:Theme[]}
}
export interface Workflow {
  revised_workstreams?:Proposal['plan']['workstreams']|null
  workflow_id:string;case_id:string;version:number;workspace_id:string|null
  status:'awaiting_review'|'awaiting_verification'|'finished'|'interrupted';tasks:Task[]
}
export interface Catalog {
  scenario_support?:string[]
  version:number;gaps:string[]
  evidence:Record<string,{task_id:string;kind:string;detail:string;financial_summary?:string;sources:string[];inputs:string[];qualified:boolean;
    conflict:boolean;complementary_sources:string[]}>
}
export interface Option {
  option_id:string;title:string;support:string[];counterevidence:string[];trade_off:string
  impact_estimate:number;feasibility_estimate:number
}
interface Assessment {option:Option;reason:string;outcome:string;score:number|null;confidence:string}
export interface Decision extends Catalog {
  outcome:string;consultant_summary:string;primary_objective:string;recommendations:Assessment[]
  alternatives:Assessment[];assumptions:string[];risks:string[];investigations:string[];scoring:string;text:string
}
export interface Reasoned {
  fallback?:boolean
  events?:{outcome:string;provider_http_status?:number|null;validation_reason?:string|null}[]
  interpretations:Record<string,{
    assessments?:{source_id:string;relevance:string;credibility:string;rationale:string;implication:string}[]
    contradictions?:{sources:string[];tension:string}[]
    themes?:{need:string;opportunity_hypothesis:string;supporting:string[];opposing:string[];complementary:string[]}[]
  }>
  feedback_references:Record<string,Record<string,string>>
  brief:Decision
  strategy?:{assumption_challenge:string;uncertainty:string;options:(Option & {rationale:string;risk:string})[]
    deferred:{evidence_id:string;reason:string}[]}
}
export interface Saved {
  decision_id:string;kind:'local'|'reasoning';created_at:string;stale:boolean;result:Decision|Reasoned|null
}
export interface Stats {
  revision:number;indexed:number;duplicates:number;hits:number;misses:number
  embedding_model:string;embedding_dimensions:number;pending_chunks:number;batch_limit:number
  embedding_usage:Record<string,{requests:number;inputs:number;failures:number;status:string;profile:string}>
  last_search?:{mode:string;reason?:string}
  documents:{name:string;digest:string;indexed_at:string;chunks:number;embedded:number}[]
}
