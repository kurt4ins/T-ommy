import { Link } from 'react-router-dom'

import type { PlanMetrics } from '../../api/types'
import { overloadView, skillGaps } from '../../domain/caveats'
import { formatHours } from '../../domain/format'
import { Alert } from '../../ui'

/**
 * What the person must know about a version before trusting it: steps taken out because the plan did not
 * fit the hours (with the three ways out), and skills the goal asks for that the catalog cannot give yet.
 */
export function PlanCaveats({ metrics }: { metrics: PlanMetrics | null }) {
  const overload = overloadView(metrics)
  const gaps = skillGaps(metrics)
  if (!overload && gaps.length === 0) return null
  return (
    <>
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
      {gaps.length > 0 && (
        <Alert tone="warning" title="Часть навыков для цели пока негде получить">
          В каталоге нет открытых возможностей, которые дают: {gaps.join('; ')}. Маршрут подводит к цели так близко, как сейчас можно, поэтому он условный.
        </Alert>
      )}
    </>
  )
}
