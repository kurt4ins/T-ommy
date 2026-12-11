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
    await expect(domain.acceptVersion(proposal.id, proposal.based_on_number! - 1)).rejects.toMatchObject({ code: 'version_conflict', status: 409 })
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

  it('suggests goals only after enough reactions in the feed', async () => {
    const feed = await domain.getFeed()
    expect(feed.suggested_goals).toEqual([])
    let latest = feed
    for (const item of feed.items.slice(0, feed.reactions_needed)) latest = await domain.react(item.id, 'like')
    expect(latest.reactions_needed).toBe(0)
    expect(latest.suggested_goals.length).toBeGreaterThanOrEqual(2)
    expect(latest.suggested_goals.length).toBeLessThanOrEqual(3)
  })
})
