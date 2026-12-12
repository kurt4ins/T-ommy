import { beforeEach, describe, expect, it } from 'vitest'

import type { DomainApi } from '../backend'
import { createMockBackend } from './backend'

/** The sample backend must keep the promises of the real one, or the screens are built against a lie. */
describe('sample backend', () => {
  let domain: DomainApi
  const now = () => new Date('2026-12-11T09:00:00Z')

  beforeEach(async () => {
    const backend = createMockBackend(window.localStorage, { now, stageMs: 0 })
    domain = backend.domain
    await backend.accounts.register({ email: 'staff@example.com', password: 'password123', age_confirmed: true, consent: true })
    await domain.createGoal({ type: 'university', title: 'Вуз', program_ids: ['prog-hse-1', 'prog-hse-2', 'prog-itmo-1'], opportunity_id: null })
  })

  async function acceptFirst() {
    const [first] = await domain.getStrategies()
    return domain.acceptVersion(first!.id, null)
  }

  it('says which internship the profile keeps the person from, and why', async () => {
    await domain.saveProfile({ track: 'spo', grade: 3, region: 'Москва', hours_per_week: 10, paid_prep: false, paid_tuition: false })

    const fit = await domain.getFit(['opp-intern-vk', 'opp-intern-tbank', 'nothing'])

    expect(fit).toEqual({
      'opp-intern-vk': ['она только для регионов Санкт-Петербург, Ленинградская область, а в профиле у тебя Москва, и переезд ты не рассматриваешь'],
      'opp-intern-tbank': [],
    })
    await domain.saveProfile({ track: 'spo', grade: 3, region: 'Москва', hours_per_week: 10, paid_prep: false, paid_tuition: false, ready_to_relocate: true })
    expect(await domain.getFit(['opp-intern-vk'])).toEqual({ 'opp-intern-vk': [] })
  })

  it('proposes two or three strategies and accepting one withdraws the others', async () => {
    const strategies = await domain.getStrategies()
    expect(strategies.length).toBeGreaterThanOrEqual(2)
    expect(strategies.length).toBeLessThanOrEqual(3)
    const accepted = await acceptFirst()
    expect((await domain.getAcceptedVersion())?.id).toBe(accepted.id)
    expect(await domain.getStrategies()).toEqual([])
  })

  it('keeps a finished step and its result through a replan', async () => {
    const accepted = await acceptFirst()
    const done = accepted.steps[0]!
    await domain.setStepProgress(done.id, { status: 'done', result: '78 баллов', actual_hours: 7, feedback: 'ok' })
    await domain.createStaffEvent({ type: 'rule_changed', target_id: 'prog-hse-1', note: '' })

    const proposal = (await domain.getReplanProposal())!
    expect(proposal.diff!.kept).toContainEqual({ step_id: done.id, title: done.title, status: 'done' })
    expect(proposal.diff!.changed.map((item) => item.step_id)).not.toContain(done.id)

    const next = await domain.acceptVersion(proposal.id, proposal.based_on_number)
    expect(next.number).toBeGreaterThan(accepted.number)
    expect(next.steps.find((step) => step.id === done.id)).toMatchObject({ status: 'done', result: '78 баллов', actual_hours: 7, feedback: 'ok' })
    expect(await domain.getReplanProposal()).toBeNull()
  })

  it('refuses to accept a proposal built on an outdated version', async () => {
    await acceptFirst()
    await domain.createStaffEvent({ type: 'rule_changed', target_id: 'prog-hse-1', note: '' })
    const proposal = (await domain.getReplanProposal())!
    await expect(domain.acceptVersion(proposal.id, proposal.based_on_number! - 1)).rejects.toMatchObject({ code: 'plan_version_stale', status: 409 })
    expect((await domain.getAcceptedVersion())?.number).toBe(proposal.based_on_number)
  })

  it('leaves the accepted route untouched when a proposal is rejected', async () => {
    const accepted = await acceptFirst()
    await domain.createStaffEvent({ type: 'deadline_moved', target_id: accepted.steps[0]!.id, note: '' })
    const proposal = (await domain.getReplanProposal())!
    await domain.rejectVersion(proposal.id)
    expect(await domain.getReplanProposal()).toBeNull()
    expect(await domain.getAcceptedVersion()).toEqual(accepted)
  })

  it('refuses a goal with more than 4 programs in one university', async () => {
    const tooMany = { type: 'university' as const, title: 'Вуз', opportunity_id: null, program_ids: ['prog-hse-1', 'prog-hse-2', 'prog-hse-3', 'prog-hse-4', 'prog-hse-1'] }
    await expect(domain.createGoal(tooMany)).rejects.toMatchObject({ code: 'too_many_variants' })
  })

  it('does not let a finished step go back to work', async () => {
    const accepted = await acceptFirst()
    const step = accepted.steps[0]!
    await domain.setStepProgress(step.id, { status: 'done', result: 'prize_winner', score: 78 })
    await expect(domain.setStepProgress(step.id, { status: 'in_progress' })).rejects.toMatchObject({ code: 'step_already_done' })
    expect((await domain.getAcceptedVersion())!.steps[0]).toMatchObject({ status: 'done', result: 'prize_winner', result_score: 78 })
  })

  it('counts the gap only when every score is known and a scenario stores nothing', async () => {
    expect((await domain.getAdmission())[0]!.result.total).toBeNull()
    for (const subject of ['math', 'informatics', 'russian']) await domain.addExamScore({ subject, kind: 'trial', score: 80 })
    const before = await domain.getAdmission()
    expect(before[0]!.result.total).toBe(240)
    const scenario = await domain.whatIf({ subject: 'math', delta: -15 })
    expect(scenario).toMatchObject({ score_before: 80, score_after: 65 })
    expect(scenario.variants[0]!.after.total).toBe(225)
    expect(await domain.getAdmission()).toEqual(before)
    expect((await domain.getExamScores()).map((score) => score.score)).toEqual([80, 80, 80])
  })

  it('suggests goals only after enough reactions and only when asked', async () => {
    const feed = await domain.getFeed()
    expect(feed.suggested_goals).toEqual([])
    await expect(domain.startGoalSuggestions()).rejects.toMatchObject({ code: 'not_enough_reactions' })
    let latest = feed
    for (const item of feed.items.slice(0, feed.reactions_needed)) latest = await domain.react(item.id, 'like')
    expect(latest.reactions_needed).toBe(0)
    expect(latest.suggested_goals).toEqual([])
    await domain.startGoalSuggestions()
    latest = await domain.getFeed()
    expect(latest.suggestions_run).toMatchObject({ trigger: 'suggest_goals', status: 'succeeded' })
    expect(latest.suggested_goals.length).toBeGreaterThanOrEqual(2)
    expect(latest.suggested_goals.length).toBeLessThanOrEqual(3)
  })

  it('names the routes a finished build run has proposed', async () => {
    expect(await domain.getBuildRun()).toBeNull()
    const run = await domain.startBuild()
    expect(run.trigger).toBe('build')
    const latest = await domain.getBuildRun()
    expect(latest?.status).toBe('succeeded')
    expect(latest?.proposal_version_ids).toEqual((await domain.getStrategies()).map((version) => version.id))
  })

  it('previews the catalog for a goal without an account', async () => {
    const preview = await domain.getPreview({ track: 'school', grade: 10, intent: 'university', today: '2026-12-11' })
    expect(preview.deadlines.length).toBeGreaterThan(0)
    expect(preview.deadlines.every((item) => item.kind !== 'internship' && !item.is_stale)).toBe(true)
    expect(preview.programs?.universities).toBeGreaterThan(0)
    const internships = await domain.getPreview({ track: 'spo', grade: 2, intent: 'internship', today: '2026-12-11' })
    expect(internships.programs).toBeNull()
    expect(internships.deadlines.some((item) => item.kind === 'internship')).toBe(true)
  })
})
