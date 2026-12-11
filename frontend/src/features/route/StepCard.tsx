import { useState } from 'react'

import { usePlanActions } from '../../api/hooks'
import type { StepFeedback } from '../../api/types'
import { formatDate, formatHours } from '../../domain/format'
import { type RouteNode, servesText } from '../../domain/graph'
import { feedbackLabels, stepKindLabel } from '../../domain/labels'
import { Alert, Button, Choice, Field, Sheet } from '../../ui'
import { errorText } from '../../ui/errors'
import { StepStatusBadge } from './StepStatus'

function DoneForm({ node, onSaved }: { node: RouteNode; onSaved: () => void }) {
  const { setProgress } = usePlanActions()
  const [result, setResult] = useState('')
  const [hours, setHours] = useState('')
  const [feedback, setFeedback] = useState<StepFeedback | null>(null)
  const hoursNumber = hours === '' ? null : Number(hours)
  const hoursInvalid = hoursNumber !== null && (!Number.isInteger(hoursNumber) || hoursNumber < 0 || hoursNumber > 2000)
  return (
    <form
      className="stack"
      onSubmit={(event) => {
        event.preventDefault()
        if (hoursInvalid) return
        setProgress.mutate(
          { stepId: node.id, body: { status: 'done', result: result.trim() || null, actual_hours: hoursNumber, feedback } },
          { onSuccess: onSaved },
        )
      }}
    >
      <Choice
        legend="Как прошло"
        columns={3}
        value={feedback}
        onChange={setFeedback}
        options={(Object.keys(feedbackLabels) as StepFeedback[]).map((value) => ({ value, label: feedbackLabels[value] }))}
      />
      <Field label="Результат, если есть" value={result} onChange={(event) => setResult(event.target.value)} hint="Например: призёр, 78 баллов, сертификат" maxLength={200} />
      <Field
        label="Сколько часов ушло"
        type="number"
        inputMode="numeric"
        min={0}
        value={hours}
        onChange={(event) => setHours(event.target.value)}
        hint={`По плану: ${formatHours(node.step.hours_planned)}`}
        error={hoursInvalid ? 'Укажи целое число часов' : null}
      />
      {setProgress.isError && <Alert tone="error">{errorText(setProgress.error)}</Alert>}
      <Button type="submit" variant="primary" loading={setProgress.isPending}>
        Сохранить
      </Button>
    </form>
  )
}

/** Everything about one step and the ways to mark progress on it. */
export function StepCard({ node, onClose }: { node: RouteNode | null; onClose: () => void }) {
  const { setProgress } = usePlanActions()
  const [marking, setMarking] = useState(false)
  const close = () => {
    setMarking(false)
    setProgress.reset()
    onClose()
  }
  if (!node) {
    return (
      <Sheet open={false} onClose={close} title="">
        {null}
      </Sheet>
    )
  }
  const { step } = node
  const serves = servesText(node.serves)
  const open = step.status === 'planned' || step.status === 'in_progress'
  return (
    <Sheet open onClose={close} title={step.title}>
      <div className="row">
        <StepStatusBadge status={step.status} />
        <span className="caption">{stepKindLabel(step.kind)}</span>
      </div>
      <dl className="metric-list">
        <div className="metric">
          <dt>Когда</dt>
          <dd>
            {formatDate(step.week_start, false)} – {formatDate(step.week_end)}
            {step.deadline_on && <strong>Дедлайн {formatDate(step.deadline_on)}</strong>}
          </dd>
        </div>
        <div className="metric">
          <dt>Время</dt>
          <dd>
            По плану {formatHours(step.hours_planned)}
            {step.actual_hours !== null && <span>, ушло {formatHours(step.actual_hours)}</span>}
          </dd>
        </div>
        {serves && (
          <div className="metric">
            <dt>Зачем</dt>
            <dd>
              <span>{serves}</span>
              {node.shared && (
                <ul className="plain-list caption">
                  {node.serves.map((label) => (
                    <li key={label}>{label}</li>
                  ))}
                </ul>
              )}
            </dd>
          </div>
        )}
        {step.status === 'done' && (
          <div className="metric">
            <dt>Результат</dt>
            <dd>
              {step.result ?? <span className="muted">Не указан</span>}
              {step.feedback && <span className="caption">Было: {feedbackLabels[step.feedback].toLowerCase()}</span>}
            </dd>
          </div>
        )}
      </dl>
      {step.status === 'not_needed' && <Alert tone="warning">Этот шаг больше не ведёт ни к одному варианту цели. Можно закончить его для себя или пропустить.</Alert>}
      {step.status === 'done' && <p className="muted">Шаг сделан. Он останется в достижениях при любой перестройке маршрута.</p>}
      {marking ? (
        <DoneForm node={node} onSaved={close} />
      ) : (
        (open || step.status === 'not_needed') && (
          <div className="stack-sm">
            {setProgress.isError && <Alert tone="error">{errorText(setProgress.error)}</Alert>}
            <Button variant="primary" onClick={() => setMarking(true)}>
              Сделал
            </Button>
            {step.status === 'planned' && (
              <Button loading={setProgress.isPending} onClick={() => setProgress.mutate({ stepId: node.id, body: { status: 'in_progress' } })}>
                Начал
              </Button>
            )}
            {open && (
              <Button variant="ghost" onClick={() => setProgress.mutate({ stepId: node.id, body: { status: 'failed' } }, { onSuccess: close })}>
                Не получилось
              </Button>
            )}
            {step.status === 'not_needed' && (
              <Button variant="ghost" onClick={() => setProgress.mutate({ stepId: node.id, body: { status: 'skipped' } }, { onSuccess: close })}>
                Пропустить
              </Button>
            )}
          </div>
        )
      )}
    </Sheet>
  )
}
