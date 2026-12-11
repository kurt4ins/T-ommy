import { useState } from 'react'

import { usePlanActions } from '../../api/hooks'
import type { AchievementResult, StepFeedback } from '../../api/types'
import { formatDate, formatHours, lastDayOfWeek } from '../../domain/format'
import { type RouteNode, servesText } from '../../domain/graph'
import { EXAM_PREP, feedbackLabels, resultLabels } from '../../domain/labels'
import { Alert, Button, Choice, Field, Sheet } from '../../ui'
import { errorText } from '../../ui/errors'
import { StepGives } from './StepGives'
import { StepKind } from './StepKind'
import { StepStatusBadge } from './StepStatus'

function DoneForm({ node, onSaved }: { node: RouteNode; onSaved: () => void }) {
  const { setProgress } = usePlanActions()
  const [result, setResult] = useState<AchievementResult | null>(null)
  const [score, setScore] = useState('')
  const [comment, setComment] = useState('')
  const [hours, setHours] = useState('')
  const [feedback, setFeedback] = useState<StepFeedback | null>(null)
  const hoursNumber = hours === '' ? null : Number(hours)
  const hoursInvalid = hoursNumber !== null && (!Number.isInteger(hoursNumber) || hoursNumber < 0 || hoursNumber > 2000)
  const scoreNumber = score === '' ? null : Number(score)
  const scoreInvalid = scoreNumber !== null && (!Number.isInteger(scoreNumber) || scoreNumber < 0 || scoreNumber > 100)
  // An olympiad ends with a place, an exam with a score. Other steps have only a note.
  const { kind } = node.step
  return (
    <form
      className="stack"
      onSubmit={(event) => {
        event.preventDefault()
        if (hoursInvalid || scoreInvalid) return
        setProgress.mutate(
          { stepId: node.id, body: { status: 'done', result, score: scoreNumber, comment: comment.trim() || null, actual_hours: hoursNumber, feedback } },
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
      {kind === 'olympiad' && (
        <Choice
          legend="С каким результатом"
          columns={3}
          value={result}
          onChange={setResult}
          options={(Object.keys(resultLabels) as AchievementResult[]).map((value) => ({ value, label: resultLabels[value] }))}
        />
      )}
      {kind === 'exam' && (
        <Field
          label="Балл, если уже известен"
          type="number"
          inputMode="numeric"
          min={0}
          max={100}
          value={score}
          onChange={(event) => setScore(event.target.value)}
          error={scoreInvalid ? 'Укажи целое число от 0 до 100' : null}
        />
      )}
      <Field label="Заметка о результате" value={comment} onChange={(event) => setComment(event.target.value)} hint="Необязательно. Например: получил сертификат" maxLength={200} />
      <p className="caption">Результат записывается один раз: потом его не изменить.</p>
      <Field
        label="Сколько часов ушло"
        type="number"
        inputMode="numeric"
        min={0}
        value={hours}
        onChange={(event) => setHours(event.target.value)}
        hint={node.hoursUnknown ? 'Оценки времени для этого шага нет' : `По плану: ${formatHours(node.step.hours_planned)}`}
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
        <span className="caption">
          <StepKind kind={step.kind} />
        </span>
      </div>
      <dl className="metric-list">
        <div className="metric">
          <dt>Когда</dt>
          <dd>
            {step.kind === EXAM_PREP && !step.deadline_on ? (
              <span>Срока нет: готовься в своём темпе до экзамена</span>
            ) : (
              <span>
                {formatDate(step.week_start, false)} – {formatDate(lastDayOfWeek(step.week_end))}
              </span>
            )}
            {step.deadline_on && <strong>Дедлайн {formatDate(step.deadline_on)}</strong>}
          </dd>
        </div>
        <div className="metric">
          <dt>Время</dt>
          <dd>
            {node.hoursUnknown ? <span>Не оценено: в каталоге нет курса, по которому можно посчитать часы</span> : <span>По плану {formatHours(step.hours_planned)}</span>}
            {step.actual_hours !== null && <span>Ушло {formatHours(step.actual_hours)}</span>}
          </dd>
        </div>
        <StepGives opportunityId={step.opportunity_id} />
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
              {step.result === null && step.result_score === null && step.result_comment === null && <span className="muted">Не указан</span>}
              {step.result !== null && <span>{resultLabels[step.result as AchievementResult] ?? step.result}</span>}
              {step.result_score !== null && <span>Балл: {step.result_score}</span>}
              {step.result_comment && <span>{step.result_comment}</span>}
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
