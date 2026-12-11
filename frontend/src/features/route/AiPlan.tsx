import { Sparkles } from 'lucide-react'
import { useState } from 'react'

import { useRoutePlan } from '../../api/hooks'
import type { RoutePlanStep } from '../../api/types'
import { formatDate, formatHours } from '../../domain/format'
import { Alert, Button, Card, Spinner } from '../../ui'
import { errorText } from '../../ui/errors'
import { StepStatusBadge } from './StepStatus'

const isOpen = (step: RoutePlanStep) => step.status === 'planned' || step.status === 'in_progress'

function when(step: RoutePlanStep): string {
  const period = `${formatDate(step.week_start, false)} — ${formatDate(step.week_end, false)}`
  const parts = [period]
  if (step.deadline_on) parts.push(`дедлайн ${formatDate(step.deadline_on)}`)
  if (step.hours_planned > 0) parts.push(formatHours(step.hours_planned))
  return parts.join(' · ')
}

/**
 * The accepted route told by the model as a plan of action: the overall logic, what to start with this
 * week and how to go through every step. Steps, dates and hours are the planner's; the model adds words.
 */
export function AiPlan({ versionId }: { versionId: string }) {
  const [asked, setAsked] = useState(false)
  const plan = useRoutePlan(versionId, asked)

  if (!asked && !plan.data) {
    return (
      <Card className="stack-sm" aria-label="План от помощника">
        <div className="row-between">
          <h2 className="row">
            <Sparkles size={20} aria-hidden />
            План действий
          </h2>
          <Button variant="primary" onClick={() => setAsked(true)}>
            Расписать план
          </Button>
        </div>
        <p className="caption">Помощник распишет, как идти по маршруту: с чего начать на этой неделе и как подойти к каждому шагу. Сроки и часы останутся те же.</p>
      </Card>
    )
  }

  if (plan.isPending) {
    return (
      <Card aria-label="План от помощника">
        <Spinner label="Помощник расписывает план. Это может занять до минуты" />
      </Card>
    )
  }

  if (plan.isError) {
    return (
      <Card className="stack-sm" aria-label="План от помощника">
        <Alert tone="error" action={<Button size="sm" onClick={() => void plan.refetch()}>Ещё раз</Button>}>
          {errorText(plan.error)}
        </Alert>
      </Card>
    )
  }

  const data = plan.data
  const open = data.steps.filter(isOpen)
  return (
    <Card className="stack" aria-label="План от помощника">
      <div className="row-between">
        <h2 className="row">
          <Sparkles size={20} aria-hidden />
          План действий
        </h2>
        <Button size="sm" loading={plan.isFetching} onClick={() => void plan.refetch()}>
          Расписать заново
        </Button>
      </div>
      {!data.by_model && (
        <Alert tone="info">Помощник сейчас недоступен, поэтому план расписан коротко, по шагам маршрута.</Alert>
      )}
      <p className="pre-line">{data.summary}</p>
      {data.this_week.length > 0 && (
        <section className="stack-sm" aria-label="На этой неделе">
          <h3>На этой неделе</h3>
          <ul>
            {data.this_week.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </section>
      )}
      {open.length > 0 && (
        <section className="stack-sm" aria-label="Как проходить шаги">
          <h3>Как проходить шаги</h3>
          <ol className="step-list">
            {open.map((step) => (
              <li key={step.step_id} className="step-row">
                <span className="row-between">
                  <strong>{step.title}</strong>
                  <StepStatusBadge status={step.status} />
                </span>
                <span className="caption">{when(step)}</span>
                {step.how && <span>{step.how}</span>}
              </li>
            ))}
          </ol>
        </section>
      )}
    </Card>
  )
}
