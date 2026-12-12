import { Link } from 'react-router-dom'

import type { PlanMetrics } from '../../api/types'
import { benefitGaps, overloadView, skillGaps, targetNotes } from '../../domain/caveats'
import { formatHours } from '../../domain/format'
import { Alert } from '../../ui'

/**
 * What the person must know about a version before trusting it: steps taken out because the plan did not
 * fit the hours (with the three ways out), skills the goal asks for that the catalog cannot give yet,
 * programs the olympiads give no benefit for (and why), and, after a failed application, where else the person can apply.
 */
export function PlanCaveats({ metrics }: { metrics: PlanMetrics | null }) {
  const overload = overloadView(metrics)
  const gaps = skillGaps(metrics)
  const targets = targetNotes(metrics)
  const benefits = benefitGaps(metrics)
  if (!overload && gaps.length === 0 && targets.length === 0 && benefits.length === 0) return null
  return (
    <>
      {targets.length > 0 && (
        <Alert tone="warning" title="Отклик не прошёл, цель остаётся" action={<Link to="/goal" className="btn btn-sm">Изменить цель</Link>}>
          <ul className="plain-list stack-sm">
            {targets.map((note) => (
              <li key={note}>{note}</li>
            ))}
          </ul>
        </Alert>
      )}
      {overload && (
        <Alert tone="warning" title={`Весь план не помещается в ${formatHours(overload.capacity)} в неделю`}>
          {overload.dropped.length > 0 && <p>Чтобы поместиться, убрано: {overload.dropped.join(', ')}.</p>}
          <p>Что можно сделать иначе:</p>
          <ul>
            {overload.exits.map((exit) => (
              <li key={exit.kind}>
                {exit.kind === 'add_hours' && <Link to="/profile">{exit.text}</Link>}
                {exit.kind === 'remove_variant' && <Link to="/goal">{exit.text}</Link>}
                {exit.kind === 'replace_step' && <span>{exit.text} (кнопка «Спросить» на экране маршрута)</span>}
              </li>
            ))}
          </ul>
        </Alert>
      )}
      {benefits.length > 0 && (
        <Alert title="Олимпиады с льготами есть не для всех вариантов цели">
          <ul className="plain-list stack-sm">
            {benefits.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        </Alert>
      )}
      {gaps.length > 0 && (
        <Alert tone="warning" title="Часть навыков для цели пока негде получить">
          В каталоге нет открытых возможностей, которые дают: {gaps.join('; ')}. Маршрут подводит к цели так близко, как сейчас можно, поэтому он условный.
        </Alert>
      )}
    </>
  )
}
