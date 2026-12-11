import { type AccountsApi, BackendError, type DomainApi } from '../backend'
import type {
  Achievement,
  AgentRun,
  AgentStage,
  ChatMessage,
  Goal,
  NotificationSettings,
  PlanVersion,
  Profile,
  Reaction,
  User,
} from '../types'
import {
  buildReplan,
  buildStrategies,
  organizations,
  programs,
  sampleOpportunities,
  sampleQuarantine,
  suggestGoals,
} from './data'

const STORAGE_KEY = 'tnav-mock-v1'
const STAGES: AgentStage[] = ['understand', 'search', 'check', 'assemble', 'compare', 'explain']
const REACTIONS_FOR_SUGGESTIONS = 5

interface StoredUser extends User {
  password: string
}

interface StoredRun {
  id: string
  trigger: AgentRun['trigger']
  started_at: number
  /** Chat runs answer this message when they finish. */
  question: string | null
  finished: boolean
}

interface State {
  users: StoredUser[]
  session_user_id: string | null
  profile: Profile | null
  achievements: Achievement[]
  goal: Goal | null
  versions: PlanVersion[]
  reactions: Record<string, Reaction>
  messages: ChatMessage[]
  runs: StoredRun[]
  settings: NotificationSettings
  seq: number
}

function emptyDomain(): Omit<State, 'users' | 'session_user_id' | 'seq'> {
  return {
    profile: null,
    achievements: [],
    goal: null,
    versions: [],
    reactions: {},
    messages: [],
    runs: [],
    settings: { deadline_reminders: true, weekly_digest: true, quiet_hours: '22:00-08:00' },
  }
}

export interface MockOptions {
  now?: () => Date
  /** How long one agent stage takes. Zero makes runs finish at once (tests). */
  stageMs?: number
}

/**
 * An in-browser stand-in for the API. Keeps its state in the given storage so a reload does not lose it.
 * It follows the rules the real backend promises: finished steps survive a replan, accepting a proposal
 * built on an outdated version is refused, a repeated "done" changes nothing.
 */
export function createMockBackend(
  storage: Pick<Storage, 'getItem' | 'setItem'>,
  options: MockOptions = {},
): { accounts: AccountsApi; domain: DomainApi } {
  const now = options.now ?? (() => new Date())
  const stageMs = options.stageMs ?? 1100

  function load(): State {
    const raw = storage.getItem(STORAGE_KEY)
    if (raw) {
      try {
        return JSON.parse(raw) as State
      } catch {
        // A broken snapshot is not worth keeping: start clean.
      }
    }
    return { users: [], session_user_id: null, seq: 0, ...emptyDomain() }
  }

  function update<T>(change: (state: State) => T): T {
    const state = load()
    const result = change(state)
    storage.setItem(STORAGE_KEY, JSON.stringify(state))
    return result
  }

  function nextId(state: State, prefix: string): string {
    state.seq += 1
    return `${prefix}-${state.seq}`
  }

  function publicUser(user: StoredUser): User {
    const { password: _password, ...rest } = user
    return rest
  }

  function runView(run: StoredRun): AgentRun {
    const elapsed = now().getTime() - run.started_at
    const index = stageMs === 0 ? STAGES.length : Math.floor(elapsed / stageMs)
    const done = run.finished || index >= STAGES.length
    return {
      id: run.id,
      trigger: run.trigger,
      status: done ? 'succeeded' : 'running',
      current_stage: done ? null : (STAGES[index] ?? null),
      completed_stages: done ? STAGES : STAGES.slice(0, index),
    }
  }

  /** Finishes the runs whose time has come: a chat run posts its answer. */
  function settleRuns(state: State): void {
    for (const run of state.runs) {
      if (run.finished || runView(run).status !== 'succeeded') continue
      run.finished = true
      if (run.trigger === 'chat') {
        state.messages.push({
          id: nextId(state, 'msg'),
          role: 'assistant',
          content:
            'Это пример ответа: агент подключится, когда его модуль будет готов. Твой вопрос сохранён, маршрут не менялся.',
          run_id: run.id,
          created_at: now().toISOString(),
          proposal_version_id: null,
        })
      }
    }
  }

  function activeRun(state: State, trigger: AgentRun['trigger']): AgentRun | null {
    const run = state.runs.findLast((item) => item.trigger === trigger)
    if (!run) return null
    const view = runView(run)
    return view.status === 'running' ? view : null
  }

  function accepted(state: State): PlanVersion | null {
    return state.versions.find((version) => version.status === 'accepted') ?? null
  }

  const accounts: AccountsApi = {
    async me() {
      const state = load()
      const user = state.users.find((item) => item.id === state.session_user_id)
      return user ? publicUser(user) : null
    },
    async register(body) {
      return update((state) => {
        const email = body.email.trim().toLowerCase()
        if (!/^\S+@\S+\.\S+$/.test(email)) throw new BackendError(422, 'invalid_email', 'Адрес почты не похож на адрес')
        if (body.password.length < 8) throw new BackendError(422, 'weak_password', 'Пароль должен быть не короче 8 символов')
        if (!body.age_confirmed) throw new BackendError(422, 'age_not_confirmed', 'Сервис доступен с 14 лет')
        if (!body.consent) throw new BackendError(422, 'consent_required', 'Нужно согласие на обработку данных')
        if (state.users.some((user) => user.email === email)) {
          throw new BackendError(409, 'email_taken', 'Эта почта уже зарегистрирована. Попробуй войти')
        }
        const user: StoredUser = {
          id: nextId(state, 'user'),
          email,
          password: body.password,
          // The sample backend has no admin tools: an address starting with "staff@" opens the staff screen.
          is_staff: email.startsWith('staff@'),
          telegram_linked: false,
          created_at: now().toISOString(),
        }
        state.users.push(user)
        state.session_user_id = user.id
        // The sample data set belongs to one person: a new account starts clean.
        Object.assign(state, emptyDomain())
        return publicUser(user)
      })
    },
    async login(body) {
      return update((state) => {
        const email = body.email.trim().toLowerCase()
        const user = state.users.find((item) => item.email === email && item.password === body.password)
        if (!user) throw new BackendError(401, 'invalid_credentials', 'Неверная почта или пароль')
        state.session_user_id = user.id
        return publicUser(user)
      })
    },
    async logout() {
      update((state) => {
        state.session_user_id = null
      })
    },
    async createTelegramLinkCode() {
      return {
        code: Math.random().toString(36).slice(2, 10).toUpperCase(),
        expires_at: new Date(now().getTime() + 15 * 60 * 1000).toISOString(),
      }
    },
    async unlinkTelegram() {
      update((state) => {
        const user = state.users.find((item) => item.id === state.session_user_id)
        if (user) user.telegram_linked = false
      })
    },
  }

  const domain: DomainApi = {
    async getProfile() {
      return load().profile
    },
    async saveProfile(profile) {
      return update((state) => (state.profile = profile))
    },

    async searchAchievementOptions(text) {
      const query = text.trim().toLowerCase()
      return sampleOpportunities(now())
        .filter((item) => item.kind === 'olympiad' || item.kind === 'course')
        .filter((item) => !query || `${item.title} ${item.organization_name}`.toLowerCase().includes(query))
    },
    async getAchievements() {
      return load().achievements
    },
    async addAchievement(body) {
      return update((state) => {
        const achievement: Achievement = { id: nextId(state, 'ach'), obtained_on: null, ...body }
        state.achievements.push(achievement)
        return achievement
      })
    },
    async removeAchievement(id) {
      update((state) => {
        state.achievements = state.achievements.filter((item) => item.id !== id)
      })
    },

    async getOrganizations() {
      return organizations
    },
    async getPrograms(organizationId) {
      return programs.filter((program) => program.organization_id === organizationId)
    },
    async getInternships() {
      return sampleOpportunities(now()).filter((item) => item.kind === 'internship')
    },
    async getGoal() {
      return load().goal
    },
    async createGoal(body) {
      return update((state) => {
        const internship = sampleOpportunities(now()).find((item) => item.id === body.opportunity_id)
        if (body.type === 'university') {
          const perUniversity = new Map<string, number>()
          for (const id of body.program_ids) {
            const program = programs.find((item) => item.id === id)
            if (!program) throw new BackendError(404, 'program_not_found', 'Программа не найдена')
            perUniversity.set(program.organization_id, (perUniversity.get(program.organization_id) ?? 0) + 1)
          }
          if (perUniversity.size === 0) throw new BackendError(422, 'goal_empty', 'Выбери хотя бы одну программу')
          if (perUniversity.size > 4 || [...perUniversity.values()].some((count) => count > 4)) {
            throw new BackendError(422, 'too_many_variants', 'В цели может быть до 4 вузов и до 4 программ в каждом')
          }
        } else if (!internship) {
          throw new BackendError(422, 'goal_empty', 'Выбери стажировку')
        }
        const goal: Goal = {
          id: nextId(state, 'goal'),
          type: body.type,
          title: body.title,
          variants:
            body.type === 'university'
              ? body.program_ids.map((id, index) => {
                  const program = programs.find((item) => item.id === id)!
                  return {
                    id: `variant-${index + 1}`,
                    program_id: id,
                    opportunity_id: null,
                    funding: 'budget' as const,
                    priority: index + 1,
                    label: `${program.organization_name} · ${program.name}`,
                  }
                })
              : [
                  {
                    id: 'variant-1',
                    program_id: null,
                    opportunity_id: internship!.id,
                    funding: null,
                    priority: 1,
                    label: `${internship!.organization_name} · ${internship!.title}`,
                  },
                ],
        }
        state.goal = goal
        state.versions = buildStrategies(goal, now())
        state.runs.push({ id: nextId(state, 'run'), trigger: 'build', started_at: now().getTime(), question: null, finished: false })
        return goal
      })
    },

    async getBuildRun() {
      return activeRun(load(), 'build')
    },
    async getStrategies() {
      const state = load()
      if (activeRun(state, 'build')) return []
      return state.versions.filter((version) => version.status === 'proposed' && version.diff === null)
    },
    async getAcceptedVersion() {
      return accepted(load())
    },
    async getReplanProposal() {
      return load().versions.find((version) => version.status === 'proposed' && version.diff !== null) ?? null
    },
    async acceptVersion(versionId, basedOnNumber) {
      return update((state) => {
        const version = state.versions.find((item) => item.id === versionId)
        if (!version || version.status !== 'proposed') {
          throw new BackendError(404, 'version_not_found', 'Эта версия маршрута больше не предлагается')
        }
        const current = accepted(state)
        if (version.diff !== null && current && current.number !== basedOnNumber) {
          throw new BackendError(409, 'version_conflict', 'Маршрут уже изменился. Посмотри свежую версию')
        }
        // Progress lives on the step, not on the version: carry it into the version being accepted.
        if (current) {
          const progress = new Map(current.steps.map((step) => [step.id, step]))
          version.steps = version.steps.map((step) => {
            const previous = progress.get(step.id)
            return previous
              ? { ...step, status: previous.status, result: previous.result, actual_hours: previous.actual_hours, feedback: previous.feedback }
              : step
          })
          current.status = 'superseded'
        }
        for (const other of state.versions) {
          if (other.id !== version.id && other.status === 'proposed') other.status = 'rejected'
        }
        version.status = 'accepted'
        return version
      })
    },
    async rejectVersion(versionId) {
      update((state) => {
        const version = state.versions.find((item) => item.id === versionId)
        if (version?.status === 'proposed') version.status = 'rejected'
      })
    },
    async setStepProgress(stepId, body) {
      update((state) => {
        for (const version of state.versions) {
          if (version.status !== 'accepted' && version.status !== 'proposed') continue
          version.steps = version.steps.map((step) => {
            if (step.id !== stepId) return step
            return {
              ...step,
              status: body.status,
              result: body.result === undefined ? step.result : body.result,
              actual_hours: body.actual_hours === undefined ? step.actual_hours : body.actual_hours,
              feedback: body.feedback === undefined ? step.feedback : body.feedback,
            }
          })
        }
      })
    },

    async getFeed() {
      const state = load()
      const items = sampleOpportunities(now())
      const count = Object.keys(state.reactions).length
      const liked = items.filter((item) => state.reactions[item.id] === 'like')
      return {
        items,
        reactions: state.reactions,
        suggested_goals: count >= REACTIONS_FOR_SUGGESTIONS ? suggestGoals(liked) : [],
        reactions_needed: Math.max(0, REACTIONS_FOR_SUGGESTIONS - count),
      }
    },
    async react(opportunityId, reaction) {
      update((state) => {
        state.reactions[opportunityId] = reaction
      })
      return domain.getFeed()
    },

    async getChat() {
      return update((state) => {
        settleRuns(state)
        return { messages: state.messages, active_run: activeRun(state, 'chat') }
      })
    },
    async sendChatMessage(content) {
      update((state) => {
        const run: StoredRun = { id: nextId(state, 'run'), trigger: 'chat', started_at: now().getTime(), question: content, finished: false }
        state.runs.push(run)
        state.messages.push({
          id: nextId(state, 'msg'),
          role: 'user',
          content,
          run_id: run.id,
          created_at: now().toISOString(),
          proposal_version_id: null,
        })
      })
      return domain.getChat()
    },

    async getCalendarUrl() {
      return `${window.location.origin}/api/calendar/sample-token.ics`
    },
    async getNotificationSettings() {
      return load().settings
    },
    async saveNotificationSettings(body) {
      return update((state) => (state.settings = body))
    },

    async getQuarantine() {
      return sampleQuarantine(now())
    },
    async getStaffEventTargets() {
      const current = accepted(load())
      const stepTargets = (current?.steps ?? [])
        .filter((step) => step.status === 'planned' || step.status === 'in_progress')
        .map((step) => ({ id: step.id, title: step.title, kind: 'opportunity' as const }))
      const programTargets = (load().goal?.variants ?? [])
        .filter((variant) => variant.program_id)
        .map((variant) => ({ id: variant.program_id!, title: variant.label, kind: 'program' as const }))
      return [...programTargets, ...stepTargets]
    },
    async createStaffEvent(body) {
      update((state) => {
        const current = accepted(state)
        if (!current) throw new BackendError(409, 'no_accepted_plan', 'Нет принятого маршрута, который можно перестроить')
        const targets = [
          ...current.steps.map((step) => ({ id: step.id, title: step.title })),
          ...(state.goal?.variants ?? []).map((variant) => ({ id: variant.program_id ?? '', title: variant.label })),
        ]
        const target = targets.find((item) => item.id === body.target_id)
        const what = body.type === 'deadline_moved' ? 'Сдвинулся срок' : 'Изменились правила приёма'
        const reason = `${what}: ${target?.title ?? 'запись каталога'}.${body.note ? ` ${body.note}` : ''}`
        // One proposal at a time: a newer event replaces the pending one.
        state.versions = state.versions.filter((version) => !(version.status === 'proposed' && version.diff !== null))
        const number = Math.max(...state.versions.map((version) => version.number)) + 1
        state.versions.push(buildReplan(current, number, reason, now()))
      })
    },
  }

  return { accounts, domain }
}
