import type {
  Achievement,
  AgentRun,
  ChatState,
  FeedState,
  Goal,
  NewAchievement,
  NewGoal,
  NotificationSettings,
  Opportunity,
  Organization,
  PlanVersion,
  Profile,
  Program,
  QuarantineItem,
  Reaction,
  StaffEvent,
  StaffEventTarget,
  StepProgress,
  TelegramLinkCode,
  User,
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

/** Everything the screens need besides accounts. Mocked until the modules' HTTP APIs are merged. */
export interface DomainApi {
  getProfile(): Promise<Profile | null>
  saveProfile(profile: Profile): Promise<Profile>

  searchAchievementOptions(text: string): Promise<Opportunity[]>
  getAchievements(): Promise<Achievement[]>
  addAchievement(body: NewAchievement): Promise<Achievement>
  removeAchievement(id: string): Promise<void>

  getOrganizations(): Promise<Organization[]>
  getPrograms(organizationId: string): Promise<Program[]>
  getInternships(): Promise<Opportunity[]>
  getGoal(): Promise<Goal | null>
  createGoal(body: NewGoal): Promise<Goal>

  /** The run that is building strategies right now, or null. */
  getBuildRun(): Promise<AgentRun | null>
  /** Versions with the status `proposed` that are strategies to compare (no replan diff). */
  getStrategies(): Promise<PlanVersion[]>
  getAcceptedVersion(): Promise<PlanVersion | null>
  /** The version a replan proposes, if one is waiting for a decision. */
  getReplanProposal(): Promise<PlanVersion | null>
  /** Fails with the code `version_conflict` when the accepted version has changed since. */
  acceptVersion(versionId: string, basedOnNumber: number | null): Promise<PlanVersion>
  rejectVersion(versionId: string): Promise<void>
  setStepProgress(stepId: string, body: StepProgress): Promise<void>

  getFeed(): Promise<FeedState>
  react(opportunityId: string, reaction: Reaction): Promise<FeedState>

  getChat(): Promise<ChatState>
  sendChatMessage(content: string): Promise<ChatState>

  getCalendarUrl(): Promise<string>
  getNotificationSettings(): Promise<NotificationSettings>
  saveNotificationSettings(body: NotificationSettings): Promise<NotificationSettings>

  getQuarantine(): Promise<QuarantineItem[]>
  getStaffEventTargets(): Promise<StaffEventTarget[]>
  createStaffEvent(body: StaffEvent): Promise<void>
}

export interface Backend {
  accounts: AccountsApi
  domain: DomainApi
  /** True for the parts that run on in-browser sample data. Screens show a notice for them. */
  mocked: { accounts: boolean; domain: boolean }
}
