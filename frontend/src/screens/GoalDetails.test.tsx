import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { GoalDetails } from './GoalDetails'

const mutate = vi.fn()
let goalType = 'university'

vi.mock('../api/hooks', () => ({
  useGoal: () => ({ data: { id: 'g1', type: goalType, title: 'Поступить', variants: [] }, isPending: false, isError: false }),
  useAdmission: () => ({ data: [], isPending: false, isError: false }),
  useAchievements: () => ({ data: [], isPending: false, isError: false }),
  useStartBuild: () => ({ mutate, isPending: false }),
  useExamScores: () => ({ data: [], isPending: false, isError: false }),
  useExamScoreActions: () => ({ add: { mutateAsync: vi.fn(), isPending: false, isError: false }, remove: { mutateAsync: vi.fn(), mutate: vi.fn(), isPending: false, isError: false } }),
  useAchievementOptions: () => ({ data: [], isPending: false, isError: false }),
  useAchievementActions: () => ({ add: { mutate: vi.fn(), isPending: false, isError: false } }),
}))

function renderScreen() {
  return render(
    <MemoryRouter initialEntries={['/goal/details']}>
      <Routes>
        <Route path="/goal/details" element={<GoalDetails />} />
        <Route path="/strategies" element={<p>Маршруты</p>} />
      </Routes>
    </MemoryRouter>,
  )
}

describe('goal details: scores and diplomas before the routes', () => {
  beforeEach(() => {
    goalType = 'university'
    mutate.mockReset()
    mutate.mockImplementation((_: unknown, options: { onSettled: () => void }) => options.onSettled())
  })

  it('asks for scores and diplomas and lets the person skip them', async () => {
    renderScreen()
    expect(screen.getByRole('heading', { name: 'Уточни прогноз' })).toBeInTheDocument()
    expect(screen.getByText(/Шаг необязательный/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Добавить диплом/ })).toBeInTheDocument()

    await userEvent.setup().click(screen.getByRole('button', { name: 'Пропустить' }))

    expect(mutate).toHaveBeenCalledTimes(1)
    expect(screen.getByText('Маршруты')).toBeInTheDocument()
  })

  it('builds the routes when the person is done', async () => {
    renderScreen()
    await userEvent.setup().click(screen.getByRole('button', { name: 'Построить маршруты' }))
    expect(mutate).toHaveBeenCalledTimes(1)
    expect(screen.getByText('Маршруты')).toBeInTheDocument()
  })

  it('has nothing to ask for an internship goal and goes on to the routes', () => {
    goalType = 'internship'
    renderScreen()
    expect(screen.getByText('Маршруты')).toBeInTheDocument()
    expect(mutate).not.toHaveBeenCalled()
  })
})
