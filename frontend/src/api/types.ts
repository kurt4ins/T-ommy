/**
 * What the screens work with.
 *
 * Everything the backend already serves comes from the generated `schema.d.ts` (docs/api/openapi.json).
 * Written by hand here: the free-form JSON of a plan version (`metrics`, `diff`), which the schema
 * leaves as an open object, and the shape of the staff's event form.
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

/** What onboarding shows before registration, from the open catalog. */
export interface PreviewRequest {
  track: Track
  grade: number
  intent: 'college' | 'university' | 'internship'
  /** "YYYY-MM-DD": deadlines before it have passed. */
  today: string
}

export interface Preview {
  /** The nearest deadlines that matter for the goal, soonest first. */
  deadlines: Opportunity[]
  /** For the university goal only: a sample of programs and the size of the catalog. */
  programs: { sample: Schema['Program'][]; programs: number; universities: number } | null
}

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
  /** The same facts with their kind. `target`: the goal's own step did not work out; the detail says where else to apply. */
  unconfirmed_fact_details?: { kind: 'admission_rules' | 'deadline' | 'benefit' | 'requirement' | 'target'; ref_id: string; title: string; detail: string }[]
  /** Ids of the steps whose effort nobody knows: their hours are zero and must not be shown as a number. */
  hours_unknown?: string[]
  /** What the goal needs and nothing open in the catalog gives. The plan is still built, as a conditional one. */
  uncovered?: UncoveredNeed[]
  /** Set when steps were taken out because the rebuilt plan did not fit the person's hours. */
  overload?: PlanOverload
  /** Why some programs of the goal got no olympiad benefit: none in the catalog, registration over, or not for the person. Ready to show. */
  benefit_gaps?: string[]
}

export interface UncoveredNeed {
  kind: 'exam_subject' | 'benefit' | 'target' | 'exploration' | 'skill'
  variant_id: string | null
  /** For `skill`: the skill's code. */
  subject: string | null
  /** For `skill`: the level the goal asks for, 1..3. */
  level: number | null
}

export interface PlanOverload {
  /** Hours a week the lighter plan was fitted into. */
  capacity: number
  /** Titles of the steps that were taken out. */
  dropped: string[]
  /** The fewest hours a week with which nothing has to be taken out. Null when no number of hours helps. */
  enough_hours_per_week: number | null
  /** The ways out the specification gives the person. */
  options: ('remove_variant' | 'replace_step' | 'add_hours')[]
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
  /** Why the route is not shown, in the server's words for the person. */
  message: string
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

// --- The agent ------------------------------------------------------------------------------------

export type SuggestedGoal = Schema['SuggestedGoalResponse']

export type AgentStage = Schema['Stage']
export type AgentRunStatus = Schema['RunStatus']
/**
 * A run of the agent. `message` is what the person reads when it ends: the explanation of the result
 * or the reason there is none. `error` is a short code for the screens, not for the person.
 */
export type AgentRun = Schema['RunResponse']

export interface FeedState {
  items: Opportunity[]
  reactions: Record<string, Reaction>
  /** Empty until there are enough reactions and the agent has picked goals. */
  suggested_goals: SuggestedGoal[]
  reactions_needed: number
  /** The latest run that picks goals by the reactions, or null if there was none. */
  suggestions_run: AgentRun | null
}

export type ChatMessage = Schema['ChatMessageResponse']

export interface ChatState {
  messages: ChatMessage[]
  active_run: AgentRun | null
}

// --- Events: what happened to the plan, and the staff's hand-made events for the demo --------------

/** How an event ended for a plan: a new version waits, the plan was updated, nothing changed, the rebuild failed. */
export type ChangeOutcome = Schema['ChangeOutcome']
/** One thing that happened to the person's plan and what it led to. */
export type PlanChange = Schema['PlanChangeResponse']

export type StaffEventType = 'deadline_moved' | 'rule_changed'

/** What the hidden form sends. `real.ts` turns it into the API's event. */
export interface StaffEvent {
  type: StaffEventType
  /** Program for `rule_changed`, opportunity for `deadline_moved`. */
  target_id: string
  /** One line for people: it becomes the reason of the rebuild. */
  note: string
}

export interface StaffEventTarget {
  id: string
  title: string
  kind: 'program' | 'opportunity'
}

/** A created event as the staff sees it: whether it is processed and what it did to every plan it touched. */
export interface StaffEventState {
  id: string
  processed: boolean
  outcomes: ChangeOutcome[]
}
