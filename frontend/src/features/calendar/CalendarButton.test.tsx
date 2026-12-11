import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import { CalendarButton } from './CalendarButton'

vi.mock('../../api/hooks', () => ({
  useCalendarUrl: () => ({ data: 'https://t.example/api/accompaniment/calendar/abc/plan.ics', isPending: false, isError: false }),
  useRotateCalendarUrl: () => ({ mutate: vi.fn(), isPending: false, isSuccess: false, isError: false }),
}))

function renderButton() {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <CalendarButton userId="u1" />
    </QueryClientProvider>,
  )
}

describe('calendar subscription button', () => {
  it('shows "!" until first opened, then stays plain until the person marks the calendar as added', async () => {
    const user = userEvent.setup()
    const { container } = renderButton()
    const button = screen.getByRole('button', { name: 'Календарь: подпишись на дедлайны' })
    expect(container.querySelector('.cal-badge-new')).toHaveTextContent('!')

    await user.click(button)
    expect(screen.getByRole('dialog', { name: 'Дедлайны в твоём календаре' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Apple или Outlook' })).toHaveAttribute('href', 'webcal://t.example/api/accompaniment/calendar/abc/plan.ics')
    expect(container.querySelector('.cal-badge-new')).toBeNull()

    await user.keyboard('{Escape}')
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(screen.getByRole('button', { name: 'Календарь: не подключён' })).not.toHaveClass('is-on')

    await user.click(screen.getByRole('button', { name: 'Календарь: не подключён' }))
    await user.click(screen.getByRole('button', { name: 'Я добавил календарь' }))
    const on = screen.getByRole('button', { name: 'Календарь: подключён' })
    expect(on).toHaveClass('is-on')
    expect(container.querySelector('.cal-badge-on')).not.toBeNull()
  })
})
