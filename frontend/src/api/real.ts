import { type AccountsApi, BackendError, type DomainApi } from './backend'
import { api, isApiError } from './client'
import type { components } from './schema'
import { nearestDeadlines, previewKinds, summarizePrograms } from '../domain/onboarding'
import type { FeedState, PlanDiff, PlanMetrics, PlanVersion, Reaction, StaffEventState, StaffEventTarget } from './types'

type Schema = components['schemas']

/** The catalog's page limit. The first version of the catalog is far smaller. */
const CATALOG_PAGE = 200

function fail(error: unknown, status: number): never {
  if (isApiError(error)) throw new BackendError(error.status_code, error.code, error.detail)
  throw new BackendError(status, 'unknown', 'Не удалось выполнить запрос. Попробуй ещё раз')
}

interface Answer<T> {
  data?: T
  error?: unknown
  response: Response
}

/** The body of a successful answer, or the API's own error. */
function body<T>({ data, error, response }: Answer<T>): T {
  if (!response.ok || data === undefined) fail(error, response.status)
  return data
}

/** For answers without a body. */
function done({ error, response }: Answer<unknown>): void {
  if (!response.ok) fail(error, response.status)
}

/** The body, or null when the API says the thing does not exist yet (`code`). */
function bodyOrNull<T>(answer: Answer<T>, code: string): T | null {
  if (answer.response.status === 404 && isApiError(answer.error) && answer.error.code === code) return null
  return body(answer)
}

export const realAccounts: AccountsApi = {
  async me() {
    const { data, error, response } = await api.GET('/api/accounts/me')
    if (response.status === 401) return null
    if (!data) fail(error, response.status)
    return data
  },
  async register(input) {
    return body(await api.POST('/api/accounts/register', { body: input }))
  },
  async login(input) {
    return body(await api.POST('/api/accounts/login', { body: input }))
  },
  async logout() {
    done(await api.POST('/api/accounts/logout'))
  },
  async createTelegramLinkCode() {
    return body(await api.POST('/api/accounts/telegram/link-code'))
  },
  async unlinkTelegram() {
    done(await api.DELETE('/api/accounts/telegram'))
  },
}

/** `metrics` and `diff` are open JSON in the schema; their shape is described in `types.ts`. */
function toVersion(version: Schema['VersionResponse']): PlanVersion {
  return {
    ...version,
    metrics: version.metrics as PlanMetrics | null,
    diff: version.diff as PlanDiff | null,
  }
}

/** A version proposed by a replan says what happened; strategies proposed for comparison do not. */
export function isReplan(version: Pick<PlanVersion, 'diff'>): boolean {
  return Boolean(version.diff?.reason)
}

interface Plan {
  accepted: PlanVersion | null
  proposed: PlanVersion[]
}

let planRequest: Promise<Plan> | null = null

/**
 * The accepted version and the versions that wait for a decision.
 * A screen asks for strategies, the accepted version and a replan proposal at the same moment:
 * the three questions share one request.
 */
function readPlan(): Promise<Plan> {
  planRequest ??= api
    .GET('/api/planning/plan')
    .then((answer) => {
      const plan = bodyOrNull(answer, 'goal_not_found')
      return {
        accepted: plan?.accepted ? toVersion(plan.accepted) : null,
        proposed: (plan?.proposed ?? []).map(toVersion),
      }
    })
    .finally(() => {
      planRequest = null
    })
  return planRequest
}

async function readFeed(): Promise<FeedState> {
  const [items, given, suggestions] = await Promise.all([
    api.GET('/api/catalog/feed').then(body),
    api.GET('/api/profile/reactions').then(body),
    api.GET('/api/agent/goal-suggestions').then(body),
  ])
  const reactions: Record<string, Reaction> = {}
  for (const item of given) reactions[item.opportunity_id] = item.reaction
  return {
    items,
    reactions,
    suggested_goals: suggestions.suggested_goals,
    reactions_needed: suggestions.reactions_needed,
    suggestions_run: suggestions.run,
  }
}

function startRun(trigger: 'build' | 'suggest_goals') {
  return api.POST('/api/agent/runs', { body: { trigger } }).then(body)
}

function toStaffEvent(event: Schema['EventResponse']): StaffEventState {
  return { id: event.id, processed: event.processed_at !== null, outcomes: (event.impacts ?? []).map((impact) => impact.outcome) }
}

/** `DomainApi` on the backend. */
export const realDomain: DomainApi = {
  async getProfile() {
    return bodyOrNull(await api.GET('/api/profile'), 'profile_not_found')
  },
  async saveProfile(profile) {
    return body(await api.PUT('/api/profile', { body: profile }))
  },

  async searchAchievementOptions(text) {
    const query = { kind: ['olympiad' as const, 'course' as const], text: text.trim() || undefined }
    return body(await api.GET('/api/catalog/opportunities', { params: { query } }))
  },
  async getAchievements() {
    return body(await api.GET('/api/profile/achievements'))
  },
  async addAchievement(input) {
    return body(await api.POST('/api/profile/achievements', { body: input }))
  },
  async removeAchievement(id) {
    done(await api.DELETE('/api/profile/achievements/{achievement_id}', { params: { path: { achievement_id: id } } }))
  },

  async getExamScores() {
    return body(await api.GET('/api/profile/exam-scores'))
  },
  async addExamScore(input) {
    return body(await api.POST('/api/profile/exam-scores', { body: input }))
  },
  async removeExamScore(id) {
    done(await api.DELETE('/api/profile/exam-scores/{score_id}', { params: { path: { score_id: id } } }))
  },

  async getOrganizations() {
    // The catalog finds organizations only by name. The goal needs universities that have programs,
    // and every program carries its university, so the list is taken from the programs.
    const programs = body(await api.GET('/api/catalog/programs', { params: { query: { limit: CATALOG_PAGE } } }))
    const names = new Map<string, string>()
    for (const program of programs) if (program.is_active) names.set(program.organization_id, program.organization_name)
    return [...names].map(([id, name]) => ({ id, name })).sort((a, b) => a.name.localeCompare(b.name, 'ru'))
  },
  async getPrograms(organizationId) {
    const query = { organization_id: organizationId, limit: CATALOG_PAGE }
    const programs = body(await api.GET('/api/catalog/programs', { params: { query } }))
    // Passing scores come with the program's details, one request per program (a university has a handful).
    return Promise.all(
      programs
        .filter((program) => program.is_active)
        .map(async (program) => {
          const details = body(await api.GET('/api/catalog/programs/{program_id}', { params: { path: { program_id: program.id } } }))
          return { ...details.program, admission_stats: details.admission_stats }
        }),
    )
  },
  async getInternships() {
    return body(await api.GET('/api/catalog/opportunities', { params: { query: { kind: ['internship'], limit: CATALOG_PAGE } } }))
  },
  async getFit(opportunityIds) {
    if (opportunityIds.length === 0) return {}
    const items = body(await api.GET('/api/planning/fit', { params: { query: { opportunity_ids: opportunityIds } } }))
    return Object.fromEntries(items.map((item) => [item.opportunity_id, item.problems]))
  },
  async getPreview({ track, grade, intent, today }) {
    const kinds = previewKinds(intent)
    const query = {
      track,
      // Courses in the catalog are marked with school grades only.
      grade: track === 'school' ? grade : undefined,
      kind: kinds.length > 0 ? kinds : undefined,
      deadline_from: today,
      limit: 50,
    }
    const [opportunities, programs] = await Promise.all([
      api.GET('/api/catalog/opportunities', { params: { query } }).then(body),
      intent === 'university' ? api.GET('/api/catalog/programs', { params: { query: { limit: CATALOG_PAGE } } }).then(body) : null,
    ])
    return { deadlines: nearestDeadlines(opportunities, today), programs: programs && summarizePrograms(programs) }
  },
  async getOpportunity(id) {
    return body(await api.GET('/api/catalog/opportunities/{opportunity_id}', { params: { path: { opportunity_id: id } } }))
  },
  async getProgramNames() {
    const programs = body(await api.GET('/api/catalog/programs', { params: { query: { limit: CATALOG_PAGE } } }))
    return Object.fromEntries(programs.map((program) => [program.id, program.name]))
  },
  async getGoal() {
    return bodyOrNull(await api.GET('/api/planning/goal'), 'goal_not_found')
  },
  async createGoal(input) {
    const create = () => api.POST('/api/planning/goal', { body: input })
    let answer = await create()
    if (answer.response.status === 409 && isApiError(answer.error) && answer.error.code === 'goal_exists') {
      // One active goal: the previous one is put aside. Its finished steps are already in the achievements.
      body(await api.POST('/api/planning/goal/close', { body: { status: 'archived' } }))
      answer = await create()
    }
    return body(answer)
  },

  startBuild: () => startRun('build'),
  async getBuildRun() {
    return body(await api.GET('/api/agent/runs/latest', { params: { query: { trigger: 'build' } } }))
  },
  async startExploration() {
    return body(await api.POST('/api/agent/exploration'))
  },
  async proposeStrategies() {
    const result = body(await api.POST('/api/planning/plan/versions', { body: {} }))
    return result.skipped.map((item) => ({
      strategy: item.strategy,
      reason: item.reason,
      message: item.message,
      messages: item.errors.map((error) => error.message),
    }))
  },
  async getStrategies() {
    return (await readPlan()).proposed.filter((version) => !isReplan(version))
  },
  async getAcceptedVersion() {
    return (await readPlan()).accepted
  },
  async getReplanProposal() {
    // The newest one: a later event replaces what an earlier one proposed.
    return (await readPlan()).proposed.filter(isReplan).sort((a, b) => b.number - a.number)[0] ?? null
  },
  async getPlanChanges() {
    return body(await api.GET('/api/accompaniment/changes'))
  },
  async acceptVersion(versionId, basedOnNumber) {
    const answer = await api.POST('/api/planning/plan/versions/{version_id}/accept', {
      params: { path: { version_id: versionId } },
      body: { based_on_number: basedOnNumber },
    })
    return toVersion(body(answer))
  },
  async rejectVersion(versionId) {
    body(await api.POST('/api/planning/plan/versions/{version_id}/reject', { params: { path: { version_id: versionId } } }))
  },
  async setStepProgress(stepId, progress) {
    body(await api.POST('/api/planning/steps/{step_id}/status', { params: { path: { step_id: stepId } }, body: progress }))
  },

  async getAdmission() {
    return body(await api.GET('/api/planning/admission')).variants
  },
  async whatIf(input) {
    return body(await api.POST('/api/planning/what-if', { body: input }))
  },

  getFeed: readFeed,
  async react(opportunityId, reaction) {
    body(await api.PUT('/api/profile/reactions/{opportunity_id}', { params: { path: { opportunity_id: opportunityId } }, body: { reaction } }))
    return readFeed()
  },
  startGoalSuggestions: () => startRun('suggest_goals'),

  async getChat() {
    return body(await api.GET('/api/agent/chat'))
  },
  async sendChatMessage(content) {
    return body(await api.POST('/api/agent/chat', { body: { content } }))
  },

  async getTelegramBot() {
    return body(await api.GET('/api/accompaniment/telegram'))
  },
  async getCalendarUrl() {
    return body(await api.GET('/api/accompaniment/calendar')).url
  },
  async rotateCalendarUrl() {
    return body(await api.POST('/api/accompaniment/calendar/rotate')).url
  },
  async getNotificationSettings() {
    return body(await api.GET('/api/accompaniment/notification-settings'))
  },
  async saveNotificationSettings(settings) {
    return body(await api.PUT('/api/accompaniment/notification-settings', { body: settings }))
  },

  async getQuarantine() {
    return body(await api.GET('/api/catalog/staff/quarantine'))
  },
  async acceptQuarantined(id) {
    done(await api.POST('/api/catalog/staff/quarantine/{version_id}/accept', { params: { path: { version_id: id } } }))
  },
  async rejectQuarantined(id) {
    done(await api.POST('/api/catalog/staff/quarantine/{version_id}/reject', { params: { path: { version_id: id } } }))
  },

  async getStaffEventTargets() {
    // The staff member demonstrates on their own plan: what it names is what an event can be about.
    const [goal, plan] = await Promise.all([realDomain.getGoal(), readPlan()])
    const targets = new Map<string, StaffEventTarget>()
    for (const variant of goal?.variants ?? []) {
      if (variant.program_id) targets.set(variant.program_id, { id: variant.program_id, title: variant.label, kind: 'program' })
    }
    for (const step of plan.accepted?.steps ?? []) {
      if (step.opportunity_id && step.status !== 'done') targets.set(step.opportunity_id, { id: step.opportunity_id, title: step.title, kind: 'opportunity' })
    }
    return [...targets.values()]
  },
  async createStaffEvent(input) {
    const about = input.type === 'rule_changed' ? { program_id: input.target_id } : { opportunity_id: input.target_id }
    // `summary` is the line people read as the reason of the rebuild.
    const event = { type: input.type, ...about, payload: input.note ? { summary: input.note } : {} }
    return toStaffEvent(body(await api.POST('/api/accompaniment/events', { body: event })))
  },
  async getStaffEvent(id) {
    return toStaffEvent(body(await api.GET('/api/accompaniment/events/{event_id}', { params: { path: { event_id: id } } })))
  },
}
