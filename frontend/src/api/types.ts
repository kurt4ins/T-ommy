/**
 * What the screens work with.
 *
 * Everything the backend already serves comes from the generated `schema.d.ts` (docs/api/openapi.json).
 * Two kinds of types are written by hand here:
 * - the free-form JSON of a plan version (`metrics`, `diff`), which the schema leaves as an open object;
 * - the draft contract of the agent and of manual events, whose endpoints are not merged yet.
 */

import type { components } from './schema'

type Schema = components['schemas']

export type User = Schema['UserResponse']
export type TelegramLinkCode = Schema['TelegramLinkCodeResponse']
export type TelegramBot = Schema['TelegramBotResponse']

export type Track = Schema['Track']
export type Funding = Schema['Funding']
export type GoalType = Schema['GoalType']
export type Strategy = Schema['Strategy']
export type StepStatus = Schema['StepStatus']
export type StepFeedback = Schema['StepFeedback']
export type PlanVersionStatus = Schema['PlanVersionStatus']
export type Feasibility = Schema['Feasibility']
export type EdgeReason = Schema['EdgeReason']
export type OpportunityKind = Schema['OpportunityKind']
export type Reaction = Schema['Reaction']
export type ExamScoreKind = Schema['ExamScoreKind']
export type ExamKind = Schema['ExamKind']

/** Answers of the onboarding. Collected before registration, saved right after it. */
export type Profile = Schema['ProfileResponse']
export type ProfileInput = Schema['ProfileRequest']

/** `score` exists in the database but is never offered to a person (decision 12). */
export type AchievementResult = Exclude<Schema['AchievementResult'], 'score'>
export type Achievement = Schema['AchievementResponse']
export type AchievementBenefit = Schema['BenefitResponse']
export interface NewAchievement {
  opportunity_id: string | null
  /** Needed only for an achievement that is not in the catalog. */
  title: string | null
  result: AchievementResult
}

export type ExamScore = Schema['ExamScoreResponse']
export type NewExamScore = Schema['ExamScoreRequest']

export type Opportunity = Schema['Opportunity']
export type Outcome = Schema['Outcome']
export type AdmissionStat = Schema['AdmissionStat']
/** A program with its passing scores: the goal screen shows last year's number next to the name. */
export type Program = Schema['Program'] & { admission_stats: AdmissionStat[] }
export type Organization = Pick<Schema['Organization'], 'id' | 'name'>

export type GoalVariant = Schema['VariantResponse']
export type Goal = Schema['GoalResponse']

export interface NewGoal {
  type: GoalType
  title: string
  /** Programs in the order of preference; for an internship a single opportunity. */
  program_ids: string[]
  opportunity_id: string | null
}

export type PlanStep = Schema['StepResponse']
export type StepEdge = Schema['EdgeResponse']

/** `plan_versions.metrics`: counted by the backend code, `risk` is added only by the agent. */
export interface PlanMetrics {
  /** The busiest week, not the average. */
  hours_per_week: number
  hours_per_week_average?: number
  /** Hours a week the plan was fitted into. */
  hours_per_week_capacity?: number
  money: number
  /** 0..1. Absent when the backend did not count it; the client then counts it from the steps. */
  shared_step_share?: number
  /** Risk in words, written by the agent. */
  risk?: string
  /** Facts the version relies on that are not confirmed for the current year, ready to show. */
  unconfirmed_facts?: string[]
  /** Ids of the steps whose effort nobody knows: their hours are zero and must not be shown as a number. */
  hours_unknown?: string[]
}

export type DiffKind = 'added' | 'removed' | 'moved' | 'replaced' | 'not_needed'

export interface PlanDiffItem {
  step_id: string
  title: string
  kind: DiffKind
  /** The schedule before and after, already in words. */
  before: string | null
  after: string | null
}

/** `plan_versions.diff`: what a version changes against the accepted one it was built on. */
export interface PlanDiff {
  /** What happened, in one sentence. Null for strategies proposed for comparison: nothing happened. */
  reason: string | null
  source_url: string | null
  changed: PlanDiffItem[]
  /** The steps that stay exactly as they were. */
  kept: { step_id: string; title: string; status: StepStatus }[]
}

export type PlanVersion = Omit<Schema['VersionResponse'], 'metrics' | 'diff' | 'created_at'> & {
  metrics: PlanMetrics | null
  diff: PlanDiff | null
}

export type StepProgress = Schema['StepStatusRequest']

export type SkipReason = Schema['SkipReason']
/** A strategy that gave no route to show, with the reasons in words. */
export interface SkippedStrategy {
  strategy: Strategy
  reason: SkipReason
  messages: string[]
}

export type AdmissionResult = Schema['AdmissionResult']
export type FundingComparison = Schema['FundingComparison']
export type SubjectLine = Schema['SubjectLine']
export type AdmissionReason = Schema['Reason']
export type BenefitState = Schema['BenefitState']
export type VariantAdmission = Schema['VariantAdmissionResponse']
export type WhatIfRequest = Schema['WhatIfRequest']
export type WhatIf = Schema['WhatIfResponse']

export type NotificationSettings = Schema['NotificationSettingsBody']
export type QuietHours = Schema['QuietHoursBody']

export type QuarantineItem = Schema['QuarantinedVersion']

// --- Draft contract: the agent (its HTTP API is not merged yet) -----------------------------------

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

// --- Draft contract: manual events for the demo (connected together with the replanning pipeline) ---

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
