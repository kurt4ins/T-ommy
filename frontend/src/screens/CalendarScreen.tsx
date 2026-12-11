import { ChevronLeft, ChevronRight, Clock, Flag } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'

import { useProfile } from '../api/hooks'
import { addDays, availableSteps, isBlocked, mondayOf, weekSchedule } from '../domain/calendar'
import { formatDate, todayIso } from '../domain/format'
import { StepCard } from '../features/route/StepCard'
import { TaskRow } from '../features/route/TaskRow'
import { usePlan } from '../features/route/usePlan'
import { DomainSampleNotice } from '../layout/Shell'
import { Button, EmptyState, LoadError, PageHeader, Spinner } from '../ui'

const DAY_NAMES = ['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс']

/** The prototype's calendar: one study week of the accepted route, laid out by days within the person's hours. */
export function CalendarScreen() {
  const { accepted, model, pending, failed } = usePlan()
  const profile = useProfile()
  const [week, setWeek] = useState(0)
  const [selected, setSelected] = useState<string | null>(null)

  if (pending || profile.isPending) return <Spinner />
  if (failed) return <LoadError error={failed.error} onRetry={() => void failed.refetch()} />
  const version = accepted.data
  const action = (
    <Link to="/conditions" className="btn btn-outline">
      <Clock size={18} aria-hidden /> Изменить нагрузку
    </Link>
  )
  if (!version || !model) {
    return (
      <>
        <PageHeader title="Календарь" lead="Учебная неделя с учётом твоего свободного времени." action={action} />
        <EmptyState title="Календарь появится вместе с маршрутом" action={<Link to="/" className="btn btn-primary">К маршруту</Link>}>
          Выбери маршрут, и шаги разложатся по дням.
        </EmptyState>
      </>
    )
  }

  const today = todayIso()
  const monday = addDays(mondayOf(today), week * 7)
  const capacity = profile.data?.hours_per_week ?? 5
  const days = weekSchedule(version.steps, monday, capacity)
  const planned = days.flat().reduce((sum, item) => sum + item.hours, 0)
  const nodes = new Map(model.nodes.map((node) => [node.id, node]))
  const next = availableSteps(version.steps, version.edges).slice(0, 5)

  return (
    <>
      <PageHeader title="Календарь" lead="Учебная неделя с учётом твоего свободного времени." action={action} />
      <DomainSampleNotice />
      <section className="card">
        <div className="row-between">
          <h2>
            {formatDate(monday, false)} — {formatDate(addDays(monday, 6), false)}
          </h2>
          <div className="row">
            <button type="button" className="icon-btn" aria-label="Предыдущая неделя" onClick={() => setWeek(week - 1)}>
              <ChevronLeft size={20} aria-hidden />
            </button>
            <Button onClick={() => setWeek(0)} disabled={week === 0}>
              Эта неделя
            </Button>
            <button type="button" className="icon-btn" aria-label="Следующая неделя" onClick={() => setWeek(week + 1)}>
              <ChevronRight size={20} aria-hidden />
            </button>
          </div>
        </div>
        <p className="muted calendar-lead">
          {capacity} ч доступно · {planned} ч запланировано
        </p>
        <div className="calendar">
          {days.map((items, index) => {
            const date = addDays(monday, index)
            return (
              <div key={date} className={`calday${date === today ? ' today' : ''}`} aria-label={`${DAY_NAMES[index]}, ${formatDate(date, false)}`}>
                <small>{DAY_NAMES[index]}</small>
                <b>{Number(date.slice(8, 10))}</b>
                {items.map((item) => (
                  <button key={item.stepId} type="button" className={`calitem${item.deadline ? ' is-deadline' : ''}`} onClick={() => setSelected(item.stepId)}>
                    <b>{item.title}</b>
                    {item.deadline && (
                      <span className="calitem-deadline">
                        <Flag size={12} aria-hidden /> Срок
                      </span>
                    )}
                    {item.hours > 0 && `${item.hours} ч`}
                  </button>
                ))}
              </div>
            )
          })}
        </div>
      </section>
      <div className="section-title">
        <h2>Ближайшие действия</h2>
      </div>
      <section className="card">
        {next.length === 0 && <p className="muted">Все доступные шаги выполнены.</p>}
        {next.map((step) => {
          const node = nodes.get(step.id)
          return node ? <TaskRow key={step.id} node={node} blocked={isBlocked(step, version.steps, version.edges)} onOpen={setSelected} /> : null
        })}
      </section>
      <StepCard node={model.nodes.find((node) => node.id === selected) ?? null} onClose={() => setSelected(null)} />
    </>
  )
}
