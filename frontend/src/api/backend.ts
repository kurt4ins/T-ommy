import type {
  Achievement,
  AgentRun,
  ChatState,
  ExamScore,
  FeedState,
  Goal,
  NewAchievement,
  NewExamScore,
  NewGoal,
  NotificationSettings,
  Opportunity,
  Organization,
  PlanVersion,
  Preview,
  PreviewRequest,
  Profile,
  ProfileInput,
  Program,
  QuarantineItem,
  Reaction,
  SkippedStrategy,
  PlanChange,
  StaffEvent,
  StaffEventState,
  StaffEventTarget,
  StepProgress,
  TelegramBot,
  TelegramLinkCode,
  User,
  VariantAdmission,
  WhatIf,
  WhatIfRequest,
} from './types'

/** A business error from the API. `message` is ready to show to the person. */
export class BackendError extends Error {
  readonly status: number
  readonly code: string

  constructor(status: number, code: string, message: string) {
    super(message)
    this.name = 'BackendError'
    this.status = status
    this.code = code
  }
}

export interface Registration {
  email: string
  password: string
  age_confirmed: boolean
  consent: boolean
}

export interface AccountsApi {
  me(): Promise<User | null>
  register(body: Registration): Promise<User>
  login(body: { email: string; password: string }): Promise<User>
  logout(): Promise<void>
  createTelegramLinkCode(): Promise<TelegramLinkCode>
  unlinkTelegram(): Promise<void>
}

/**
 * Everything the screens need besides accounts.
 *
 * The real implementation is in `real.ts`, the in-browser one for the mode without a backend in `mock/`.
 */
export interface DomainApi {
  getProfile(): Promise<Profile | null>
  saveProfile(profile: ProfileInput): Promise<Profile>

  searchAchievementOptions(text: string): Promise<Opportunity[]>
  getAchievements(): Promise<Achievement[]>
  addAchievement(body: NewAchievement): Promise<Achievement>
  removeAchievement(id: string): Promise<void>

  getExamScores(): Promise<ExamScore[]>
  addExamScore(body: NewExamScore): Promise<ExamScore>
  removeExamScore(id: string): Promise<void>

  /** Universities that have programs in the catalog. */
  getOrganizations(): Promise<Organization[]>
  getPrograms(organizationId: string): Promise<Program[]>
  getInternships(): Promise<Opportunity[]>
  /** For each opportunity, what in the profile keeps the person from it as a goal. An empty list: it fits. */
  getFit(opportunityIds: string[]): Promise<Record<string, string[]>>
  /** Works without an account: onboarding shows it before registration. */
  getPreview(request: PreviewRequest): Promise<Preview>
  /** One record of the catalog: what a step of the route is about. */
  getOpportunity(id: string): Promise<Opportunity>
  /** Names of all programs of the catalog by id, to say which programs a benefit works for. */
  getProgramNames(): Promise<Record<string, string>>
  getGoal(): Promise<Goal | null>
  /** Replaces the active goal if there is one: finished steps stay in the achievements. */
  createGoal(body: NewGoal): Promise<Goal>

  /**
   * Asks the agent for routes to compare. The answer comes later: poll `getBuildRun`.
   * Fails with `agent_busy` while another run of the person goes on and with `agent_run_limit` after the day's limit.
   */
  startBuild(): Promise<AgentRun>
  /** The latest run that builds routes, whatever its status, or null if there was none. */
  getBuildRun(): Promise<AgentRun | null>
  /**
   * Builds the routes by the planning code alone, without the agent's choice and explanation.
   * Returns the strategies that gave nothing to show, with the reasons.
   */
  proposeStrategies(): Promise<SkippedStrategy[]>
  /** No goal in mind: creates the goal "try different things" and asks the agent for a route of easy steps. */
  startExploration(): Promise<AgentRun>
  /** Versions with the status `proposed` that are strategies to compare (not a replan). */
  getStrategies(): Promise<PlanVersion[]>
  getAcceptedVersion(): Promise<PlanVersion | null>
  /** The version a replan proposes, if one is waiting for a decision. */
  getReplanProposal(): Promise<PlanVersion | null>
  /** What has happened to the person's plan lately and what it led to, newest first. */
  getPlanChanges(): Promise<PlanChange[]>
  /** Fails with the code `plan_version_stale` when the accepted version has changed since. */
  acceptVersion(versionId: string, basedOnNumber: number | null): Promise<PlanVersion>
  rejectVersion(versionId: string): Promise<void>
  setStepProgress(stepId: string, body: StepProgress): Promise<void>

  /** The person's total, last year's passing score and the gap, for every program of the goal. */
  getAdmission(): Promise<VariantAdmission[]>
  /** The same numbers with one score shifted. Stores nothing. */
  whatIf(body: WhatIfRequest): Promise<WhatIf>

  getFeed(): Promise<FeedState>
  react(opportunityId: string, reaction: Reaction): Promise<FeedState>
  /** Asks the agent for two or three goals by the reactions. Fails with `not_enough_reactions` before there are enough. */
  startGoalSuggestions(): Promise<AgentRun>

  getChat(): Promise<ChatState>
  sendChatMessage(content: string): Promise<ChatState>

  getTelegramBot(): Promise<TelegramBot>
  getCalendarUrl(): Promise<string>
  /** Issues a new link; the previous one stops working. */
  rotateCalendarUrl(): Promise<string>
  getNotificationSettings(): Promise<NotificationSettings>
  saveNotificationSettings(body: NotificationSettings): Promise<NotificationSettings>

  getQuarantine(): Promise<QuarantineItem[]>
  /** A person vouches for the extraction: it is published. */
  acceptQuarantined(id: string): Promise<void>
  rejectQuarantined(id: string): Promise<void>
  /** What can be named in a hand-made event: programs of the staff member's own goal and opportunities of their accepted route. */
  getStaffEventTargets(): Promise<StaffEventTarget[]>
  /** Records the event. It is processed in the background: ask `getStaffEvent` what it did. */
  createStaffEvent(body: StaffEvent): Promise<StaffEventState>
  getStaffEvent(id: string): Promise<StaffEventState>
}

export interface Backend {
  accounts: AccountsApi
  domain: DomainApi
  /** True for the parts that run on in-browser sample data. Screens show a notice for them. */
  mocked: { accounts: boolean; domain: boolean }
}
