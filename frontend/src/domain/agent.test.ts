import { describe, expect, it } from 'vitest'

import { BackendError } from '../api/backend'
import type { AgentRun } from '../api/types'
import { isActive, isAgentNotNow, isRefused, refusalText, stagesOf } from './agent'

const run = (patch: Partial<AgentRun>): AgentRun => ({
  id: 'run-1',
  trigger: 'build',
  status: 'running',
  current_stage: 'search',
  completed_stages: ['understand'],
  message: null,
  error: null,
  proposal_version_ids: [],
  created_at: '2026-12-11T05:00:00Z',
  finished_at: null,
  ...patch,
})

describe('agent runs', () => {
  it('treats a queued and a running run as going on', () => {
    expect(isActive(run({ status: 'queued', current_stage: null }))).toBe(true)
    expect(isActive(run({}))).toBe(true)
    expect(isActive(run({ status: 'succeeded' }))).toBe(false)
    expect(isActive(null)).toBe(false)
  })

  it('treats a failure and an exceeded limit as a refusal, not a success', () => {
    expect(isRefused(run({ status: 'failed' }))).toBe(true)
    expect(isRefused(run({ status: 'limit_exceeded' }))).toBe(true)
    expect(isRefused(run({ status: 'succeeded' }))).toBe(false)
    expect(isRefused(run({}))).toBe(false)
  })

  it("shows the server's words about a refusal and its own when there are none", () => {
    expect(refusalText(run({ status: 'failed', message: 'Маршрут не прошёл проверку' }))).toBe('Маршрут не прошёл проверку.')
    expect(refusalText(run({ status: 'failed', message: 'Уже с точкой.' }))).toBe('Уже с точкой.')
    expect(refusalText(run({ status: 'failed', message: ' ' }))).toMatch(/не удалось подготовить маршрут/)
    expect(refusalText(run({ status: 'failed', trigger: 'suggest_goals' }))).toMatch(/подобрать цели/)
  })

  it('lists fewer stages for picking goals than for building a route', () => {
    expect(stagesOf('build')).toHaveLength(6)
    expect(stagesOf('suggest_goals')).toEqual(['understand', 'search', 'check', 'explain'])
  })

  it('tells "not now" from a breakage', () => {
    expect(isAgentNotNow(new BackendError(409, 'agent_busy', 'Я ещё работаю'))).toBe(true)
    expect(isAgentNotNow(new BackendError(409, 'agent_run_limit', 'Лимит'))).toBe(true)
    expect(isAgentNotNow(new BackendError(409, 'goal_unreachable', 'Маршрут к этой цели сейчас не построить'))).toBe(true)
    expect(isAgentNotNow(new BackendError(500, 'unknown', 'Сломалось'))).toBe(false)
    expect(isAgentNotNow(null)).toBe(false)
  })
})
