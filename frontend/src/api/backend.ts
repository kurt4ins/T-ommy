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
  Profile,
  ProfileInput,
  Program,
  QuarantineItem,
  Reaction,
  SkippedStrategy,
  StaffEvent,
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
 * The real implementation is in `real.ts`. Manual events are not served by the backend yet and are
 * reported as not connected: see `Backend.pending`.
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
  getStaffEventTargets(): Promise<StaffEventTarget[]>
  createStaffEvent(body: StaffEvent): Promise<void>
}

export interface Backend {
  accounts: AccountsApi
  domain: DomainApi
  /** True for the parts that run on in-browser sample data. Screens show a notice for them. */
  mocked: { accounts: boolean; domain: boolean }
  /**
   * True for the parts whose backend is not merged yet and that cannot honestly run on samples
   * next to real data. Screens say that the part is not connected instead of showing examples.
   */
  pending: { staffEvents: boolean }
}
