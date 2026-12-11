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

  it('builds the feed from the catalog and the reactions, and suggests no goals of its own', async () => {
    routes.set('GET /api/catalog/feed', () => [{ id: 'opp1', title: 'Курс' }])
    routes.set('GET /api/profile/reactions', () => [
      { opportunity_id: 'opp7', reaction: 'like' },
      { opportunity_id: 'opp8', reaction: 'dislike' },
    ])
    expect(await realDomain.getFeed()).toMatchObject({
      items: [{ id: 'opp1' }],
      reactions: { opp7: 'like', opp8: 'dislike' },
      suggested_goals: [],
      reactions_needed: 3,
    })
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
