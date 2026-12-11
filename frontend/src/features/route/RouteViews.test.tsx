import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import { buildRouteModel } from '../../domain/graph'
import { step, variants, version } from '../../test/fixtures'
import { RouteGraph } from './RouteGraph'
import { StepList } from './StepList'

vi.mock('../../domain/layout', () => ({
  layoutRoute: vi.fn(() => Promise.reject(new Error('layout failed'))),
}))

const model = buildRouteModel(
  version({
    steps: [
      step('exam', { title: 'ЕГЭ', status: 'planned', week_start: '2027-05-31', deadline_on: '2027-06-01', hours_planned: 12 }),
      step('olymp', { title: 'Олимпиада', status: 'done', serves_variant_ids: ['v1', 'v2'], week_start: '2027-02-01' }),
      step('extra', { title: 'Лишний курс', status: 'not_needed', week_start: '2027-01-04' }),
    ],
    edges: [{ from_step_id: 'olymp', to_step_id: 'exam', reason: 'requirement' }],
  }),
  variants,
)

describe('StepList', () => {
  it('lists every step once, prerequisites first', () => {
    render(<StepList model={model} onSelect={() => {}} />)
    const titles = within(screen.getByRole('list', { name: 'Шаги маршрута' }))
      .getAllByRole('button')
      .map((button) => button.querySelector('.step-node-title')?.textContent)
    expect(titles).toEqual(['Лишний курс', 'Олимпиада', 'ЕГЭ'])
  })

  it('shows the status in words and says which variants a shared step serves', () => {
    render(<StepList model={model} onSelect={() => {}} />)
    const shared = screen.getByRole('button', { name: /Олимпиада/ })
    expect(shared).toHaveTextContent('Сделан')
    expect(shared).toHaveTextContent('Общий шаг для 2 вариантов: ВШЭ, ИТМО')
    expect(shared).toHaveClass('is-shared')
    const single = screen.getByRole('button', { name: /ЕГЭ/ })
    expect(single).toHaveTextContent('Запланирован')
    expect(single).toHaveTextContent('Дедлайн 1 июня 2027 · 12 часов')
    expect(single).not.toHaveClass('is-shared')
    expect(screen.getByRole('button', { name: /Лишний курс/ })).toHaveTextContent('Больше не нужен для цели')
  })

  it('shows own exam preparation with its own name, no invented hours and as a shared step', () => {
    const own = buildRouteModel(
      version({
        metrics: { hours_per_week: 0, money: 0, hours_unknown: ['prep'] },
        steps: [step('prep', { kind: 'exam_prep', title: 'Подготовка к экзамену: математика', hours_planned: 0, serves_variant_ids: ['v1', 'v2', 'v3'] })],
      }),
      variants,
    )
    render(<StepList model={own} onSelect={() => {}} />)
    const row = screen.getByRole('button', { name: /Подготовка к экзамену/ })
    expect(row).toHaveTextContent('Самоподготовка')
    expect(row).toHaveTextContent('Без срока · время не оценено')
    expect(row).not.toHaveTextContent('0 часов')
    expect(row).toHaveTextContent('Общий шаг для 3 вариантов: ВШЭ, ИТМО')
    expect(row).toHaveClass('is-shared')
  })

  it('ends a step without a deadline on the last day of its last week', () => {
    const course = buildRouteModel(version({ steps: [step('course', { week_start: '2027-01-04', week_end: '2027-01-11' })] }), variants)
    render(<StepList model={course} onSelect={() => {}} />)
    expect(screen.getByRole('button', { name: /Шаг course/ })).toHaveTextContent('До 17 января 2027 · 10 часов')
  })

  it('opens a step on tap', async () => {
    const onSelect = vi.fn()
    render(<StepList model={model} onSelect={onSelect} />)
    await userEvent.click(screen.getByRole('button', { name: /ЕГЭ/ }))
    expect(onSelect).toHaveBeenCalledWith('exam')
  })
})

describe('RouteGraph', () => {
  it('tells the screen to fall back to the list when the layout cannot be computed', async () => {
    const onLayoutError = vi.fn()
    render(<RouteGraph model={model} onSelect={() => {}} onLayoutError={onLayoutError} />)
    await waitFor(() => expect(onLayoutError).toHaveBeenCalledTimes(1))
    expect(screen.queryByTestId('route-graph')).toBeNull()
  })
})
