import createClient from 'openapi-fetch'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import type { paths } from './schema'

type Handler = (request: Request) => unknown | Promise<unknown>

const calls: string[] = []
const routes = new Map<string, Handler>()

const reply = (body: unknown, status = 200) =>
  new Response(body === undefined ? null : JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })
const failure = (status: number, code: string, detail = 'Текст от сервера') => reply({ status_code: status, code, detail }, status)

async function fakeFetch(request: Request): Promise<Response> {
  const url = new URL(request.url)
  const key = `${request.method} ${url.pathname}`
  calls.push(key + url.search)
  const handler = routes.get(key)
  if (!handler) return failure(500, 'no_route', key)
  const result = await handler(request)
  return result instanceof Response ? result : reply(result)
}

vi.mock('./client', async (original) => ({
  ...(await original<typeof import('./client')>()),
  api: createClient<paths>({ baseUrl: 'http://api.test/', fetch: fakeFetch }),
}))

const { realDomain } = await import('./real')

const version = (number: number, extra: Record<string, unknown> = {}) => ({
  id: `v${number}`,
  number,
  status: 'proposed',
  steps: [],
  edges: [],
  metrics: null,
  diff: { changed: [], kept: [], reason: null, source_url: null, base_version: null },
  based_on_number: null,
  ...extra,
})

beforeEach(() => {
  calls.length = 0
  routes.clear()
})

describe('real backend', () => {
  it('treats "no profile yet" and "no goal yet" as nothing, not as an error', async () => {
    routes.set('GET /api/profile', () => failure(404, 'profile_not_found'))
    routes.set('GET /api/planning/goal', () => failure(404, 'goal_not_found'))
    expect(await realDomain.getProfile()).toBeNull()
    expect(await realDomain.getGoal()).toBeNull()
  })

  it("passes the API's own words of a refusal to the screen", async () => {
    routes.set('PUT /api/profile', () => failure(422, 'invalid_hours', 'Укажи от 1 до 100 часов в неделю'))
    const save = realDomain.saveProfile({ track: 'school', grade: 10, region: 'Москва', hours_per_week: 0, paid_prep: false, paid_tuition: false })
    await expect(save).rejects.toMatchObject({ status: 422, code: 'invalid_hours', message: 'Укажи от 1 до 100 часов в неделю' })
  })

  it('splits what waits for a decision into strategies and a replan, with one request for the plan', async () => {
    routes.set('GET /api/planning/plan', () => ({
      accepted: version(1, { status: 'accepted' }),
      proposed: [
        version(2, { based_on_number: 1 }),
        version(3, { based_on_number: 1, diff: { changed: [], kept: [], reason: 'Вуз изменил правила приёма', source_url: null } }),
        version(4, { based_on_number: 1, diff: { changed: [], kept: [], reason: 'Сдвинулся срок', source_url: null } }),
      ],
    }))
    const [strategies, accepted, replan] = await Promise.all([realDomain.getStrategies(), realDomain.getAcceptedVersion(), realDomain.getReplanProposal()])
    expect(strategies.map((item) => item.number)).toEqual([2])
    expect(accepted?.number).toBe(1)
    expect(replan?.number).toBe(4)
    expect(calls).toEqual(['GET /api/planning/plan'])
  })

  it('has no plan to show while there is no goal', async () => {
    routes.set('GET /api/planning/plan', () => failure(404, 'goal_not_found'))
    expect(await realDomain.getStrategies()).toEqual([])
    expect(await realDomain.getAcceptedVersion()).toBeNull()
  })

  it('sends back the version the proposal was built on when accepting', async () => {
    let sent: unknown
    routes.set('POST /api/planning/plan/versions/v3/accept', async (request) => {
      sent = await request.json()
      return version(3, { status: 'accepted' })
    })
    await realDomain.acceptVersion('v3', 1)
    expect(sent).toEqual({ based_on_number: 1 })
  })

  it('puts the previous goal aside when a new one is chosen', async () => {
    let attempts = 0
    routes.set('POST /api/planning/goal', () => {
      attempts += 1
      return attempts === 1 ? failure(409, 'goal_exists') : reply({ id: 'g2', title: 'Новая', variants: [] }, 201)
    })
    routes.set('POST /api/planning/goal/close', () => ({ id: 'g1' }))
    const goal = await realDomain.createGoal({ type: 'university', title: 'Новая', program_ids: ['p1'], opportunity_id: null })
    expect(goal.id).toBe('g2')
    expect(calls).toEqual(['POST /api/planning/goal', 'POST /api/planning/goal/close', 'POST /api/planning/goal'])
  })

  it('reports why a strategy gave no route', async () => {
    routes.set('POST /api/planning/plan/versions', () =>
      reply(
        {
          versions: [version(1)],
          skipped: [
            { strategy: 'olympiads', reason: 'empty', errors: [] },
            { strategy: 'combined', reason: 'invalid', errors: [{ code: 'week_overload', message: 'Неделя перегружена', step_key: null, details: {} }] },
          ],
        },
        201,
      ),
    )
    expect(await realDomain.proposeStrategies()).toEqual([
      { strategy: 'olympiads', reason: 'empty', messages: [] },
      { strategy: 'combined', reason: 'invalid', messages: ['Неделя перегружена'] },
    ])
  })

  it('lists the universities that have active programs', async () => {
    routes.set('GET /api/catalog/programs', () => [
      { id: 'p1', organization_id: 'o2', organization_name: 'Университет ИТМО', is_active: true },
      { id: 'p2', organization_id: 'o1', organization_name: 'НИУ ВШЭ', is_active: true },
      { id: 'p3', organization_id: 'o1', organization_name: 'НИУ ВШЭ', is_active: true },
      { id: 'p4', organization_id: 'o3', organization_name: 'Закрытый вуз', is_active: false },
    ])
    expect(await realDomain.getOrganizations()).toEqual([
      { id: 'o1', name: 'НИУ ВШЭ' },
      { id: 'o2', name: 'Университет ИТМО' },
    ])
  })

  it('gives every program of a university its passing scores', async () => {
    routes.set('GET /api/catalog/programs', () => [{ id: 'p1', organization_id: 'o1', is_active: true }])
    routes.set('GET /api/catalog/programs/p1', () => ({
      program: { id: 'p1', name: 'Программная инженерия', organization_id: 'o1' },
      admission_stats: [{ year: 2026, funding: 'budget', passing_score: 297, places: 120 }],
      exam_requirements: [],
    }))
    const [program] = await realDomain.getPrograms('o1')
    expect(program).toMatchObject({ name: 'Программная инженерия', admission_stats: [{ year: 2026, passing_score: 297 }] })
    expect(calls[0]).toContain('organization_id=o1')
  })

  const run = (extra: Record<string, unknown> = {}) => ({
    id: 'run1',
    trigger: 'build',
    status: 'queued',
    current_stage: null,
    completed_stages: [],
    message: null,
    error: null,
    proposal_version_ids: [],
    created_at: '2026-12-11T05:00:00Z',
    finished_at: null,
    ...extra,
  })

  it('builds the feed from the catalog, the reactions and what the agent has suggested', async () => {
    routes.set('GET /api/catalog/feed', () => [{ id: 'opp1', title: 'Курс' }])
    routes.set('GET /api/profile/reactions', () => [
      { opportunity_id: 'opp7', reaction: 'like' },
      { opportunity_id: 'opp8', reaction: 'dislike' },
    ])
    routes.set('GET /api/agent/goal-suggestions', () => ({ suggested_goals: [], reactions_needed: 3, run: null }))
    expect(await realDomain.getFeed()).toEqual({
      items: [{ id: 'opp1', title: 'Курс' }],
      reactions: { opp7: 'like', opp8: 'dislike' },
      suggested_goals: [],
      reactions_needed: 3,
      suggestions_run: null,
    })
    const failed = run({ trigger: 'suggest_goals', status: 'failed', error: 'model_unavailable', message: 'Сейчас не удалось' })
    routes.set('GET /api/agent/goal-suggestions', () => ({ suggested_goals: [], reactions_needed: 0, run: failed }))
    expect((await realDomain.getFeed()).suggestions_run).toMatchObject({ status: 'failed', message: 'Сейчас не удалось' })
  })

  it('asks the agent for routes and for goals with the right kind of run', async () => {
    const sent: unknown[] = []
    routes.set('POST /api/agent/runs', async (request) => {
      sent.push(await request.json())
      return reply(run(), 201)
    })
    expect(await realDomain.startBuild()).toMatchObject({ id: 'run1', status: 'queued' })
    await realDomain.startGoalSuggestions()
    expect(sent).toEqual([{ trigger: 'build' }, { trigger: 'suggest_goals' }])
  })

  it('reads the latest run that builds routes, and nothing when there was none', async () => {
    routes.set('GET /api/agent/runs/latest', () => reply(null))
    expect(await realDomain.getBuildRun()).toBeNull()
    expect(calls[0]).toContain('trigger=build')
    routes.set('GET /api/agent/runs/latest', () => run({ status: 'failed', error: 'model_unavailable' }))
    expect(await realDomain.getBuildRun()).toMatchObject({ status: 'failed', error: 'model_unavailable' })
  })

  it("passes the agent's \"not now\" with its code, so the screen can show it calmly", async () => {
    routes.set('POST /api/agent/runs', () => failure(409, 'agent_busy', 'Я ещё работаю над прошлым запросом'))
    routes.set('POST /api/agent/chat', () => failure(409, 'agent_run_limit', 'На сегодня запросы закончились'))
    await expect(realDomain.startBuild()).rejects.toMatchObject({ code: 'agent_busy', message: 'Я ещё работаю над прошлым запросом' })
    await expect(realDomain.sendChatMessage('Почему так?')).rejects.toMatchObject({ code: 'agent_run_limit' })
  })

  it('sends a chat message and returns the dialog with the run that answers it', async () => {
    routes.set('POST /api/agent/chat', async (request) => {
      const { content } = (await request.json()) as { content: string }
      return reply({ messages: [{ id: 'm1', role: 'user', content, run_id: 'run1', created_at: '2026-12-11T05:00:00Z', proposal_version_id: null }], active_run: run({ trigger: 'chat' }) }, 201)
    })
    const chat = await realDomain.sendChatMessage('Почему так?')
    expect(chat.messages).toMatchObject([{ role: 'user', content: 'Почему так?' }])
    expect(chat.active_run).toMatchObject({ trigger: 'chat', status: 'queued' })
  })

  it('turns the staff form into an event about a program or an opportunity', async () => {
    const sent: unknown[] = []
    routes.set('POST /api/accompaniment/events', async (request) => {
      sent.push(await request.json())
      return reply({ id: 'e1', type: 'rule_changed', processed_at: null, impacts: [] }, 201)
    })
    expect(await realDomain.createStaffEvent({ type: 'rule_changed', target_id: 'p1', note: 'Новый минимальный балл' })).toEqual({ id: 'e1', processed: false, outcomes: [] })
    await realDomain.createStaffEvent({ type: 'deadline_moved', target_id: 'o1', note: '' })
    expect(sent).toEqual([
      { type: 'rule_changed', program_id: 'p1', payload: { summary: 'Новый минимальный балл' } },
      { type: 'deadline_moved', opportunity_id: 'o1', payload: {} },
    ])
  })

  it('reads what a processed event did to the plans, a failed rebuild included', async () => {
    routes.set('GET /api/accompaniment/events/e1', () => ({
      id: 'e1',
      processed_at: '2026-12-11T05:01:00Z',
      impacts: [
        { plan_id: 'a', resolution: 'proposed', outcome: 'proposed', plan_version_id: 'v2' },
        { plan_id: 'b', resolution: 'no_change', outcome: 'failed', plan_version_id: null },
      ],
    }))
    expect(await realDomain.getStaffEvent('e1')).toEqual({ id: 'e1', processed: true, outcomes: ['proposed', 'failed'] })
  })

  it("offers the staff member's own programs and unfinished steps as what an event can be about", async () => {
    routes.set('GET /api/planning/goal', () => ({ id: 'g', variants: [{ id: 'var1', program_id: 'p1', label: 'ВШЭ · ПИ' }] }))
    routes.set('GET /api/planning/plan', () => ({
      accepted: version(1, {
        status: 'accepted',
        steps: [
          { id: 's1', opportunity_id: 'o1', title: 'Олимпиада', status: 'planned' },
          { id: 's2', opportunity_id: 'o2', title: 'Курс', status: 'done' },
          { id: 's3', opportunity_id: null, title: 'Подготовка', status: 'planned' },
        ],
      }),
      proposed: [],
    }))
    expect(await realDomain.getStaffEventTargets()).toEqual([
      { id: 'p1', title: 'ВШЭ · ПИ', kind: 'program' },
      { id: 'o1', title: 'Олимпиада', kind: 'opportunity' },
    ])
  })

  it('previews a university goal by the nearest deadlines for the grade and a sample of programs, without an account', async () => {
    routes.set('GET /api/catalog/opportunities', () => [
      { id: 'later', title: 'Б', deadline_on: '2027-02-01', is_stale: false },
      { id: 'none', title: 'В', deadline_on: null, is_stale: false },
      { id: 'soon', title: 'А', deadline_on: '2026-12-20', is_stale: false },
    ])
    routes.set('GET /api/catalog/programs', () => [
      { id: 'p1', organization_id: 'o1', organization_name: 'НИУ ВШЭ', is_active: true },
      { id: 'p2', organization_id: 'o1', organization_name: 'НИУ ВШЭ', is_active: true },
      { id: 'p3', organization_id: 'o2', organization_name: 'ИТМО', is_active: true },
    ])
    const preview = await realDomain.getPreview({ track: 'school', grade: 10, intent: 'university', today: '2026-12-11' })
    expect(preview.deadlines.map((item) => item.id)).toEqual(['soon', 'later'])
    expect(preview.programs).toMatchObject({ programs: 3, universities: 2 })
    expect(preview.programs?.sample.map((program) => program.id)).toEqual(['p1', 'p3'])
    const query = new URLSearchParams(calls.find((call) => call.startsWith('GET /api/catalog/opportunities'))!.split('?')[1])
    expect(query.get('track')).toBe('school')
    expect(query.get('grade')).toBe('10')
    expect(query.get('deadline_from')).toBe('2026-12-11')
    expect(query.getAll('kind')).toEqual(['olympiad', 'course', 'exam', 'event'])
  })

  it('previews an internship goal by internships alone and does not send a college year as a school grade', async () => {
    routes.set('GET /api/catalog/opportunities', () => [])
    const preview = await realDomain.getPreview({ track: 'spo', grade: 2, intent: 'internship', today: '2026-12-11' })
    expect(preview).toEqual({ deadlines: [], programs: null })
    expect(calls).toHaveLength(1)
    const query = new URLSearchParams(calls[0]!.split('?')[1])
    expect(query.get('grade')).toBeNull()
    expect(query.getAll('kind')).toEqual(['internship'])
  })

  it('searches achievements among olympiads and courses only', async () => {
    routes.set('GET /api/catalog/opportunities', () => [])
    await realDomain.searchAchievementOptions('  проба ')
    const query = new URLSearchParams(calls[0]!.split('?')[1])
    expect(query.getAll('kind')).toEqual(['olympiad', 'course'])
    expect(query.get('text')).toBe('проба')
  })

  it('saves quiet hours as an object and their absence as null', async () => {
    const sent: unknown[] = []
    routes.set('PUT /api/accompaniment/notification-settings', async (request) => {
      const body = await request.json()
      sent.push(body)
      return body
    })
    await realDomain.saveNotificationSettings({ deadline_reminders: true, weekly_digest: false, quiet_hours: { from: '23:00', to: '07:30' } })
    await realDomain.saveNotificationSettings({ deadline_reminders: true, weekly_digest: false, quiet_hours: null })
    expect(sent).toEqual([
      { deadline_reminders: true, weekly_digest: false, quiet_hours: { from: '23:00', to: '07:30' } },
      { deadline_reminders: true, weekly_digest: false, quiet_hours: null },
    ])
  })
})
