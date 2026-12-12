import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import { compareStrategies } from '../../domain/comparison'
import { step, variants, version } from '../../test/fixtures'
import { StrategyComparison } from './StrategyComparison'

const exams = version({
  id: 'exams',
  number: 1,
  strategy: 'exams',
  metrics: { hours_per_week: 11, money: 4900, risk: 'Всё решает один экзамен' },
  steps: [step('ege', { title: 'ЕГЭ', deadline_on: '2027-06-01', serves_variant_ids: ['v1', 'v2'] }), step('prep')],
})
const olympiads = version({
  id: 'olympiads',
  number: 2,
  strategy: 'olympiads',
  feasibility: 'conditional',
  metrics: { hours_per_week: 6, money: 0, unconfirmed_facts: ['Льгота 2027 года не подтверждена'] },
  steps: [step('olymp', { serves_variant_ids: ['v1', 'v2'] })],
})

function renderComparison(onChoose = vi.fn()) {
  const comparison = compareStrategies([exams, olympiads], variants, 8, '2027-01-10')
  render(<StrategyComparison comparison={comparison} onChoose={onChoose} busyId={null} />)
  return onChoose
}

describe('StrategyComparison', () => {
  it('shows hours, money, deadlines, risk and shared steps of every strategy', () => {
    renderComparison()
    const card = within(screen.getByRole('article', { name: 'Через ЕГЭ' }))
    expect(card.getByText('до 11 часов в неделю')).toBeInTheDocument()
    expect(card.getByText('4 900 ₽')).toBeInTheDocument()
    expect(card.getByText('1 июня')).toBeInTheDocument()
    expect(card.getByText('Всё решает один экзамен')).toBeInTheDocument()
    expect(card.getByText('50%')).toBeInTheDocument()
    expect(card.getByText(/1 из 2 шагов/)).toBeInTheDocument()
  })

  it('explains that the share of shared steps is not a chance of admission', () => {
    renderComparison()
    const card = within(screen.getByRole('article', { name: 'Через ЕГЭ' }))
    expect(card.getByText(/Это не шанс поступления/)).toBeInTheDocument()
  })

  it('does not show shared steps when the goal has a single variant: they would always be zero', () => {
    const comparison = compareStrategies([exams, olympiads], variants.slice(0, 1), 8, '2027-01-10')
    render(<StrategyComparison comparison={comparison} onChoose={vi.fn()} busyId={null} />)
    expect(screen.queryByText('Общие шаги')).toBeNull()
  })

  it('says for which programs the olympiads give no benefit and why', () => {
    const partial = version({
      ...olympiads,
      metrics: { hours_per_week: 6, money: 0, benefit_gaps: ['Для «Компьютерные технологии» в каталоге нет олимпиад с льготами при поступлении'] },
    })
    render(<StrategyComparison comparison={compareStrategies([partial], variants, 8, '2027-01-10')} onChoose={vi.fn()} busyId={null} />)
    expect(screen.getByText('Олимпиады с льготами есть не для всех вариантов цели')).toBeInTheDocument()
    expect(screen.getByText(/Для «Компьютерные технологии» в каталоге нет олимпиад/)).toBeInTheDocument()
  })

  it('says in words when a strategy does not fit the hours of the person', () => {
    renderComparison()
    expect(within(screen.getByRole('article', { name: 'Через ЕГЭ' })).getByText('На 3 часа больше, чем у тебя есть')).toBeInTheDocument()
    expect(within(screen.getByRole('article', { name: 'Через олимпиады' })).queryByText(/больше, чем у тебя есть/)).toBeNull()
  })

  it('marks the lightest strategy and the conditional one with its unconfirmed facts', () => {
    renderComparison()
    const card = within(screen.getByRole('article', { name: 'Через олимпиады' }))
    expect(card.getByText('Меньше всего')).toBeInTheDocument()
    expect(card.getByText('Условный')).toBeInTheDocument()
    expect(card.getByText('Льгота 2027 года не подтверждена')).toBeInTheDocument()
    expect(card.getByText('Бесплатно')).toBeInTheDocument()
  })

  it('does not invent a risk or a deadline that the plan does not have', () => {
    renderComparison()
    const card = within(screen.getByRole('article', { name: 'Через олимпиады' }))
    expect(card.getByText('Оценки риска нет')).toBeInTheDocument()
    expect(card.getByText('Шагов с жёстким сроком нет')).toBeInTheDocument()
  })

  it('shows the busiest week with the average beside it', () => {
    const peak = version({ id: 'peak', strategy: 'combined', metrics: { hours_per_week: 7.5, hours_per_week_average: 4, money: 0 }, steps: [step('a')] })
    render(<StrategyComparison comparison={compareStrategies([peak], variants, 8, '2027-01-10')} onChoose={() => {}} busyId={null} />)
    expect(screen.getByText('до 7,5 часа в неделю')).toBeInTheDocument()
    expect(screen.getByText('В самую загруженную неделю, в среднем 4 часа')).toBeInTheDocument()
  })

  it('does not show zero hours for a route whose effort nobody has counted', () => {
    const own = version({
      id: 'own',
      metrics: { hours_per_week: 0, money: 0, hours_unknown: ['prep'] },
      steps: [step('prep', { kind: 'exam_prep', hours_planned: 0 })],
    })
    render(<StrategyComparison comparison={compareStrategies([own], variants, 8, '2027-01-10')} onChoose={() => {}} busyId={null} />)
    expect(screen.getByText('Не оценена')).toBeInTheDocument()
    expect(screen.getByText('Без 1 шага, время которых не оценено')).toBeInTheDocument()
    expect(screen.queryByText(/0 часов/)).toBeNull()
  })

  it('hands the chosen strategy to the caller', async () => {
    const onChoose = renderComparison()
    await userEvent.click(within(screen.getByRole('article', { name: 'Через олимпиады' })).getByRole('button', { name: 'Выбрать этот маршрут' }))
    expect(onChoose).toHaveBeenCalledTimes(1)
    expect(onChoose.mock.calls[0]![0].version.id).toBe('olympiads')
  })
})
