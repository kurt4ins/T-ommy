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
    expect(card.getByText('11 часов в неделю')).toBeInTheDocument()
    expect(card.getByText('4 900 ₽')).toBeInTheDocument()
    expect(card.getByText('1 июня')).toBeInTheDocument()
    expect(card.getByText('Всё решает один экзамен')).toBeInTheDocument()
    expect(card.getByText('50%')).toBeInTheDocument()
    expect(card.getByText(/1 из 2 шагов/)).toBeInTheDocument()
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

  it('hands the chosen strategy to the caller', async () => {
    const onChoose = renderComparison()
    await userEvent.click(within(screen.getByRole('article', { name: 'Через олимпиады' })).getByRole('button', { name: 'Выбрать этот маршрут' }))
    expect(onChoose).toHaveBeenCalledTimes(1)
    expect(onChoose.mock.calls[0]![0].version.id).toBe('olympiads')
  })
})
