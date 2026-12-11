/**
 * Draft contract for the endpoints that are not in docs/api/openapi.json yet.
 *
 * Accounts come from the generated `schema.d.ts`. Everything else here mirrors the
 * dataclasses in the backend `interface.py` files (snake_case, UUID strings, ISO dates)
 * plus the few fields the screens need on top. When a module's HTTP API is merged,
 * its types move to the generated schema and the matching block here is deleted.
 */

import type { components } from './schema'

export type User = components['schemas']['UserResponse']

export type Track = 'school' | 'spo'
export type Funding = 'budget' | 'paid'
export type GoalType = 'university' | 'internship' | 'exploration'
export type Strategy = 'exams' | 'olympiads' | 'combined' | 'custom'
export type StepStatus = 'planned' | 'in_progress' | 'done' | 'failed' | 'skipped' | 'not_needed'
export type StepFeedback = 'easy' | 'ok' | 'hard'
export type PlanVersionStatus = 'proposed' | 'accepted' | 'rejected' | 'superseded'
export type Feasibility = 'confirmed' | 'conditional'
export type EdgeReason = 'requirement' | 'next_stage'
export type OpportunityKind = 'olympiad' | 'course' | 'internship' | 'exam' | 'event'
export type AchievementResult = 'participant' | 'prize_winner' | 'winner'
export type Reaction = 'like' | 'dislike'

/** Answers of the onboarding. Collected before registration, saved right after it. */
export interface Profile {
  track: Track
  /** School grade (8–11) or college year (1–4). */
  grade: number
  region: string
  hours_per_week: number
  paid_prep: boolean
  paid_tuition: boolean
}

export interface Achievement {
  id: string
  opportunity_id: string | null
  title: string
  result: AchievementResult
  obtained_on: string | null
}

export interface NewAchievement {
  opportunity_id: string | null
  title: string
  result: AchievementResult
}

export interface Opportunity {
  id: string
  organization_name: string
  kind: OpportunityKind
  title: string
  url: string | null
  format: string | null
  price: number | null
  hours_total: number | null
  hours_per_week: number | null
  starts_on: string | null
  deadline_on: string | null
  is_stale: boolean
  verified_at: string | null
  /** What it gives, already phrased for a person by the backend. */
  outcome_summary: string | null
}

export interface AdmissionStat {
  year: number
  funding: Funding
  passing_score: number | null
}

export interface Program {
  id: string
  organization_id: string
  organization_name: string
  name: string
  code: string | null
  tuition_price: number | null
  max_total_score: number | null
  admission_stats: AdmissionStat[]
}

export interface Organization {
  id: string
  name: string
}

export interface GoalVariant {
  id: string
  program_id: string | null
  opportunity_id: string | null
  funding: Funding | null
  priority: number
  /** Short name for chips: "ИТМО · ПМИ". */
  label: string
}

export interface Goal {
  id: string
  type: GoalType
  title: string
  variants: GoalVariant[]
}

export interface NewGoal {
  type: GoalType
  title: string
  /** Programs in the order of preference; for an internship a single opportunity. */
  program_ids: string[]
  opportunity_id: string | null
}

export interface PlanStep {
  id: string
  opportunity_id: string | null
  kind: string
  title: string
  status: StepStatus
  week_start: string
  week_end: string
  deadline_on: string | null
  hours_planned: number
  priority: number
  /** Goal variants the step works for. More than one makes it a shared node. */
  serves_variant_ids: string[]
  result: string | null
  actual_hours: number | null
  feedback: StepFeedback | null
}

export interface StepEdge {
  from_step_id: string
  to_step_id: string
  reason: EdgeReason
}

export interface PlanMetrics {
  hours_per_week: number
  money: number
  /** 0..1. Absent when the backend did not count it; the client then counts it from the steps. */
  shared_step_share?: number
  /** Risk in words, written by the agent. */
  risk?: string
  /** Facts the version relies on that are not confirmed for the current year. */
  unconfirmed_facts?: string[]
}

export type DiffKind = 'added' | 'removed' | 'moved' | 'replaced' | 'not_needed'

export interface PlanDiffItem {
  step_id: string
  title: string
  kind: DiffKind
  before: string | null
  after: string | null
}

export interface PlanDiff {
  /** What happened, in one sentence, with the source. */
  reason: string
  source_url: string | null
  changed: PlanDiffItem[]
  /** Titles of the steps that stay exactly as they were. */
  kept: { step_id: string; title: string; status: StepStatus }[]
}

export interface PlanVersion {
  id: string
  goal_id: string
  number: number
  strategy: Strategy
  status: PlanVersionStatus
  feasibility: Feasibility
  summary: string | null
  metrics: PlanMetrics | null
  steps: PlanStep[]
  edges: StepEdge[]
  /** Present on a version proposed by a replan. */
  diff: PlanDiff | null
  /** Number of the accepted version the proposal was built on. Sent back on accept. */
  based_on_number: number | null
}

export interface StepProgress {
  status: StepStatus
  result?: string | null
  actual_hours?: number | null
  feedback?: StepFeedback | null
}

export interface SuggestedGoal {
  id: string
  type: GoalType
  title: string
  /** Price of the path: duration and load, phrased by the backend. */
  duration: string
  hours_per_week: number
  key_steps: string[]
  program_ids: string[]
  opportunity_id: string | null
}

export interface FeedState {
  items: Opportunity[]
  reactions: Record<string, Reaction>
  /** Empty until there are enough reactions. */
  suggested_goals: SuggestedGoal[]
  reactions_needed: number
}

export type AgentStage = 'understand' | 'search' | 'check' | 'assemble' | 'compare' | 'explain'
export type AgentRunStatus = 'queued' | 'running' | 'succeeded' | 'failed' | 'limit_exceeded'

export interface AgentRun {
  id: string
  trigger: 'build' | 'replan' | 'chat' | 'suggest_goals'
  status: AgentRunStatus
  /** Stage in progress; null before the start and after the end. */
  current_stage: AgentStage | null
  completed_stages: AgentStage[]
}

export interface ChatMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
  run_id: string | null
  created_at: string
  /** Set when the answer comes with a plan proposal to confirm. */
  proposal_version_id: string | null
}

export interface ChatState {
  messages: ChatMessage[]
  active_run: AgentRun | null
}

export interface NotificationSettings {
  deadline_reminders: boolean
  weekly_digest: boolean
  /** "22:00-08:00" or null when notifications may come at any time. */
  quiet_hours: string | null
}

export type TelegramLinkCode = components['schemas']['TelegramLinkCodeResponse']

export interface QuarantineItem {
  id: string
  opportunity_title: string
  source_url: string
  created_at: string
  /** Names of the automatic checks that failed. */
  failed_checks: string[]
  source_excerpt: string | null
}

export type StaffEventType = 'deadline_moved' | 'rule_changed'

export interface StaffEvent {
  type: StaffEventType
  /** Program for `rule_changed`, opportunity for `deadline_moved`. */
  target_id: string
  note: string
}

export interface StaffEventTarget {
  id: string
  title: string
  kind: 'program' | 'opportunity'
}
