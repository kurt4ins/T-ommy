import { type AccountsApi, BackendError, type DomainApi } from '../backend'
import type {
  Achievement,
  AgentRun,
  AgentStage,
  ChatMessage,
  ExamScore,
  Goal,
  NotificationSettings,
  PlanVersion,
  Profile,
  Reaction,
  User,
  VariantAdmission,
} from '../types'
import {
  buildReplan,
  buildStrategies,
  organizations,
  programs,
  sampleAdmission,
  sampleOpportunities,
  sampleQuarantine,
  suggestGoals,
} from './data'
import { nearestDeadlines, previewKinds, summarizePrograms } from '../../domain/onboarding'

const STORAGE_KEY = 'tnav-mock-v2'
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
  exam_scores: ExamScore[]
  goal: Goal | null
  versions: PlanVersion[]
  reactions: Record<string, Reaction>
  messages: ChatMessage[]
  runs: StoredRun[]
  settings: NotificationSettings
  calendar_token: number
  /** Quarantine entries the staff has already decided on. */
  reviewed: string[]
  seq: number
}

function emptyDomain(): Omit<State, 'users' | 'session_user_id' | 'seq'> {
  return {
    profile: null,
    achievements: [],
    exam_scores: [],
    goal: null,
    versions: [],
    reactions: {},
    messages: [],
    runs: [],
    settings: { deadline_reminders: true, weekly_digest: true, quiet_hours: { from: '22:00', to: '08:00' } },
    calendar_token: 1,
    reviewed: [],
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
      message: null,
      error: null,
      proposal_version_ids: [],
      created_at: new Date(run.started_at).toISOString(),
      finished_at: done ? new Date(run.started_at + STAGES.length * stageMs).toISOString() : null,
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
            'Это пример ответа: в режиме примеров помощник не подключён. Твой вопрос сохранён, маршрут не менялся.',
          run_id: run.id,
          created_at: now().toISOString(),
          proposal_version_id: null,
        })
      }
    }
  }

  function latestRun(state: State, trigger: AgentRun['trigger']): AgentRun | null {
    const run = state.runs.findLast((item) => item.trigger === trigger)
    return run ? runView(run) : null
  }

  function activeRun(state: State, trigger: AgentRun['trigger']): AgentRun | null {
    const view = latestRun(state, trigger)
    return view?.status === 'running' ? view : null
  }

  /** As on the server: one run of the person at a time. */
  function startRun(state: State, trigger: AgentRun['trigger'], question: string | null = null): StoredRun {
    if (state.runs.some((item) => runView(item).status === 'running')) {
      throw new BackendError(409, 'agent_busy', 'Я ещё работаю над прошлым запросом. Дождись ответа и напиши снова')
    }
    const run: StoredRun = { id: nextId(state, 'run'), trigger, started_at: now().getTime(), question, finished: false }
    state.runs.push(run)
    return run
  }

  function rebuildStrategies(state: State): void {
    if (!state.goal) throw new BackendError(404, 'goal_not_found', 'У тебя пока нет цели. Выбери её, и мы построим маршрут')
    const kept = state.versions.filter((version) => version.status !== 'proposed' || version.diff !== null)
    const first = Math.max(0, ...kept.map((version) => version.number))
    const fresh = buildStrategies(state.goal, now()).map((version, index) => ({ ...version, id: `version-${first + index + 1}`, number: first + index + 1 }))
    state.versions = [...kept, ...fresh]
  }

  function accepted(state: State): PlanVersion | null {
    return state.versions.find((version) => version.status === 'accepted') ?? null
  }

  function admission(state: State): VariantAdmission[] {
    const paid = state.profile?.paid_tuition ?? false
    return (state.goal?.variants ?? []).flatMap((variant) => {
      const program = programs.find((item) => item.id === variant.program_id)
      if (!program) return []
      return [
        {
          variant_id: variant.id,
          program_id: program.id,
          label: variant.label,
          funding: variant.funding,
          result: sampleAdmission(program, state.exam_scores, paid ? ['budget', 'paid'] : ['budget']),
        },
      ]
    })
  }

  function calendarUrl(state: State): string {
    return `${window.location.origin}/api/accompaniment/calendar/sample-token-${state.calendar_token}/plan.ics`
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
      return update((state) => (state.profile = { format: 'any', prep_budget_monthly: null, ready_to_relocate: null, ...profile }))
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
        const picked = sampleOpportunities(now()).find((item) => item.id === body.opportunity_id)
        const title = picked?.title ?? body.title?.trim()
        if (!title) throw new BackendError(422, 'achievement_invalid', 'Выбери достижение из каталога или впиши название')
        const achievement: Achievement = {
          id: nextId(state, 'ach'),
          opportunity_id: body.opportunity_id,
          title,
          result: body.result,
          obtained_on: null,
          link: null,
          step_id: null,
          benefits: [],
        }
        state.achievements.push(achievement)
        return achievement
      })
    },
    async removeAchievement(id) {
      update((state) => {
        state.achievements = state.achievements.filter((item) => item.id !== id)
      })
    },

    async getExamScores() {
      return load().exam_scores
    },
    async addExamScore(body) {
      return update((state) => {
        if (!Number.isInteger(body.score) || body.score < 0 || body.score > 100) {
          throw new BackendError(422, 'exam_score_invalid', 'Балл должен быть целым числом от 0 до 100')
        }
        const score: ExamScore = { id: nextId(state, 'score'), taken_on: null, ...body }
        // One final and one predicted score per subject; trial scores pile up.
        if (body.kind !== 'trial') {
          state.exam_scores = state.exam_scores.filter((item) => !(item.subject === body.subject && item.kind === body.kind))
        }
        state.exam_scores.push(score)
        return score
      })
    },
    async removeExamScore(id) {
      update((state) => {
        state.exam_scores = state.exam_scores.filter((item) => item.id !== id)
      })
    },

    async getOrganizations() {
      return organizations
    },
    async getPrograms(organizationId) {
      return programs.filter((program) => program.organization_id === organizationId)
    },
    async getOpportunity(id) {
      const found = sampleOpportunities(now()).find((item) => item.id === id)
      if (!found) throw new BackendError(404, 'opportunity_not_found', 'Такой записи в каталоге нет')
      return found
    },
    async getProgramNames() {
      return Object.fromEntries(programs.map((program) => [program.id, program.name]))
    },
    async getPreview({ track, grade, intent, today }) {
      const kinds = previewKinds(intent)
      const matching = sampleOpportunities(now()).filter(
        (item) =>
          (kinds.length === 0 || kinds.includes(item.kind)) &&
          (item.audience_track === 'any' || item.audience_track === null || item.audience_track === track) &&
          (track !== 'school' || ((item.grade_min ?? 0) <= grade && grade <= (item.grade_max ?? 11))),
      )
      return { deadlines: nearestDeadlines(matching, today), programs: intent === 'university' ? summarizePrograms(programs) : null }
    },
    async getInternships() {
      return sampleOpportunities(now()).filter((item) => item.kind === 'internship')
    },
    async getFit(opportunityIds) {
      // The sample checks only the region: enough to show how a goal out of reach looks.
      const profile = load().profile
      const known = new Map(sampleOpportunities(now()).map((item) => [item.id, item]))
      return Object.fromEntries(
        opportunityIds.flatMap((id) => {
          const item = known.get(id)
          if (!item) return []
          const regions = item.requirements.flatMap((requirement) => (requirement.type === 'region' ? ((requirement.value?.regions as string[] | undefined) ?? []) : []))
          const away = profile && !profile.ready_to_relocate && regions.length > 0 && !regions.includes(profile.region)
          return [[id, away ? [`она только для ${regions.length > 1 ? 'регионов' : 'региона'} ${regions.join(', ')}, а в профиле у тебя ${profile.region}, и переезд ты не рассматриваешь`] : []]]
        }),
      )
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
          status: 'active',
          target_date: null,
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
        return goal
      })
    },

    async startBuild() {
      return update((state) => {
        rebuildStrategies(state)
        return runView(startRun(state, 'build'))
      })
    },
    async getBuildRun() {
      const state = load()
      const run = latestRun(state, 'build')
      if (run?.status !== 'succeeded') return run
      return { ...run, proposal_version_ids: state.versions.filter((version) => version.status === 'proposed' && version.diff === null).map((version) => version.id) }
    },
    async proposeStrategies() {
      update(rebuildStrategies)
      return []
    },
    async startExploration() {
      return update((state) => {
        if (state.goal) throw new BackendError(409, 'goal_exists', 'У тебя уже есть цель')
        state.goal = { id: nextId(state, 'goal'), type: 'exploration', title: 'Попробовать разные направления', status: 'active', target_date: null, variants: [] }
        state.versions = buildStrategies(state.goal, now())
        return runView(startRun(state, 'build'))
      })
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
          throw new BackendError(409, 'plan_version_stale', 'План успел измениться. Посмотри свежую версию и реши ещё раз')
        }
        // Progress lives on the step, not on the version: carry it into the version being accepted.
        if (current) {
          const progress = new Map(current.steps.map((step) => [step.id, step]))
          version.steps = version.steps.map((step) => {
            const previous = progress.get(step.id)
            return previous
              ? {
                  ...step,
                  status: previous.status,
                  result: previous.result,
                  result_score: previous.result_score,
                  result_comment: previous.result_comment,
                  actual_hours: previous.actual_hours,
                  feedback: previous.feedback,
                  completed_at: previous.completed_at,
                }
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
            // What is done stays done, as on the real backend.
            if (step.status === 'done' && body.status !== 'done') {
              throw new BackendError(409, 'step_already_done', 'Этот шаг уже выполнен. Сделанное не отменяется')
            }
            return {
              ...step,
              status: body.status,
              result: body.result ?? step.result,
              result_score: body.score ?? step.result_score,
              result_comment: body.comment ?? step.result_comment,
              actual_hours: body.actual_hours ?? step.actual_hours,
              feedback: body.feedback ?? step.feedback,
              completed_at: body.status === 'done' ? (step.completed_at ?? now().toISOString()) : step.completed_at,
            }
          })
        }
      })
    },

    async getAdmission() {
      return admission(load())
    },
    async whatIf(body) {
      const state = load()
      const current = state.exam_scores.findLast((score) => score.subject === body.subject)
      if (!current) throw new BackendError(422, 'what_if_no_score', 'По этому предмету пока нет балла. Добавь его в профиле, и сценарий заработает')
      if (body.delta % 5 !== 0) throw new BackendError(422, 'what_if_step', 'Сдвигать балл можно шагами по 5')
      const after = Math.min(100, Math.max(0, current.score + body.delta))
      const shifted = admission({ ...state, exam_scores: [...state.exam_scores, { ...current, score: after }] })
      return {
        subject: body.subject,
        exam_kind: body.exam_kind ?? 'ege',
        delta: after - current.score,
        score_before: current.score,
        score_after: after,
        variants: admission(state).map((item, index) => ({
          variant_id: item.variant_id,
          program_id: item.program_id,
          label: item.label,
          before: item.result,
          after: shifted[index]!.result,
        })),
      }
    },

    async getFeed() {
      const state = load()
      const all = sampleOpportunities(now())
      const count = Object.keys(state.reactions).length
      const liked = all.filter((item) => state.reactions[item.id] === 'like')
      const suggestions = latestRun(state, 'suggest_goals')
      return {
        // As on the real backend: what the person has reacted to leaves the feed.
        items: all.filter((item) => !(item.id in state.reactions)),
        reactions: state.reactions,
        // Shown once the person has asked for them and the run has finished.
        suggested_goals: suggestions?.status === 'succeeded' ? suggestGoals(liked) : [],
        reactions_needed: Math.max(0, REACTIONS_FOR_SUGGESTIONS - count),
        suggestions_run: suggestions,
      }
    },
    async startGoalSuggestions() {
      return update((state) => {
        const left = REACTIONS_FOR_SUGGESTIONS - Object.keys(state.reactions).length
        if (left > 0) throw new BackendError(422, 'not_enough_reactions', `Отметь ещё ${left} в ленте, и я предложу цели`)
        return runView(startRun(state, 'suggest_goals'))
      })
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
        const run = startRun(state, 'chat', content)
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

    async getTelegramBot() {
      return { configured: true, username: 'tnavigator_sample_bot', link_template: 'https://t.me/tnavigator_sample_bot?start={code}' }
    },
    async getCalendarUrl() {
      return calendarUrl(load())
    },
    async rotateCalendarUrl() {
      return update((state) => {
        state.calendar_token += 1
        return calendarUrl(state)
      })
    },
    async getNotificationSettings() {
      return load().settings
    },
    async saveNotificationSettings(body) {
      return update((state) => (state.settings = body))
    },

    async getQuarantine() {
      const reviewed = new Set(load().reviewed)
      return sampleQuarantine(now()).filter((item) => !reviewed.has(item.id))
    },
    async acceptQuarantined(id) {
      update((state) => void state.reviewed.push(id))
    },
    async rejectQuarantined(id) {
      update((state) => void state.reviewed.push(id))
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
    async getStaffEvent(id) {
      return { id, processed: true, outcomes: ['proposed'] }
    },
    async getPlanChanges() {
      return []
    },
    async createStaffEvent(body) {
      return update((state) => {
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
        return { id: nextId(state, 'event'), processed: true, outcomes: ['proposed' as const] }
      })
    },
  }

  return { accounts, domain }
}
