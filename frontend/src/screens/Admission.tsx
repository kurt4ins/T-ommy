import { Minus, Plus, X } from 'lucide-react'
import { type FormEvent, useState } from 'react'
import { Link } from 'react-router-dom'

import { useAdmission, useExamScoreActions, useExamScores, useGoal, useProfile, useWhatIf } from '../api/hooks'
import type { AdmissionResult, ExamScoreKind, VariantAdmission, WhatIf } from '../api/types'
import {
  basisLabels,
  benefitStateLabels,
  gapChangeText,
  gapView,
  passingText,
  problemTexts,
  requiredSubjects,
  rulesNote,
  scoreKey,
  shiftableSubjects,
  shownComparisons,
  splitScoreKey,
} from '../domain/admission'
import { formatDate, formatSigned } from '../domain/format'
import { examScoreKindLabels, subjectCodes, subjectLabel } from '../domain/labels'
import { DomainSampleNotice } from '../layout/Shell'
import { Alert, Badge, Button, Card, EmptyState, Field, LoadError, PageHeader, Select, Spinner } from '../ui'
import { errorText } from '../ui/errors'

const SHIFT_STEP = 5
const MAX_SHIFT = 100

/** The person's exam scores. Trial, predicted and final scores are kept apart: a forecast never replaces a fact. */
function Scores({ required }: { required: string[] }) {
  const scores = useExamScores()
  const { add, remove } = useExamScoreActions()
  // Subjects the goal's programs ask for go first; the rest of the catalog's list follows.
  const subjects = [...required, ...subjectCodes.filter((code) => !required.includes(code))]
  const [subject, setSubject] = useState('')
  const [kind, setKind] = useState<ExamScoreKind>('trial')
  const [score, setScore] = useState('')
  const chosen = subject || subjects[0] || ''
  const number = Number(score)
  const valid = score !== '' && Number.isInteger(number) && number >= 0 && number <= 100

  function submit(event: FormEvent) {
    event.preventDefault()
    if (!valid || !chosen) return
    // Clears the field only if the person has not started typing the next score meanwhile.
    add.mutate({ subject: chosen, kind, score: number }, { onSuccess: () => setScore((current) => (current === score ? '' : current)) })
  }

  return (
    <Card className="stack">
      <div>
        <h3>Твои баллы</h3>
        <p className="caption">В расчёт идёт итоговый балл, если его нет, то прогноз, а потом самый свежий пробный.</p>
      </div>
      {scores.isPending && <Spinner />}
      {scores.isError && <LoadError error={scores.error} onRetry={() => void scores.refetch()} />}
      {scores.data?.length === 0 && <p className="muted">Баллов пока нет. Добавь хотя бы пробные, и покажем разрыв с проходным.</p>}
      {scores.data && scores.data.length > 0 && (
        <ul className="option-list">
          {scores.data.map((item) => (
            <li key={item.id} className="option">
              <div className="grow">
                <div className="option-title">
                  {subjectLabel(item.subject)}: {item.score}
                </div>
                <div className="caption">
                  {examScoreKindLabels[item.kind]}
                  {item.taken_on && ` · ${formatDate(item.taken_on)}`}
                </div>
              </div>
              <button type="button" className="icon-btn" aria-label={`Убрать балл: ${subjectLabel(item.subject)}, ${item.score}`} onClick={() => remove.mutate(item.id)}>
                <X size={18} aria-hidden />
              </button>
            </li>
          ))}
        </ul>
      )}
      <form className="score-form" onSubmit={submit}>
        <Select label="Предмет" value={chosen} onChange={(event) => setSubject(event.target.value)}>
          {subjects.map((code) => (
            <option key={code} value={code}>
              {subjectLabel(code)}
            </option>
          ))}
        </Select>
        <Select label="Какой балл" value={kind} onChange={(event) => setKind(event.target.value as ExamScoreKind)}>
          {(Object.keys(examScoreKindLabels) as ExamScoreKind[]).map((value) => (
            <option key={value} value={value}>
              {examScoreKindLabels[value]}
            </option>
          ))}
        </Select>
        <Field label="Балл" type="number" inputMode="numeric" min={0} max={100} value={score} onChange={(event) => setScore(event.target.value)} />
        <Button type="submit" loading={add.isPending} disabled={!valid}>
          Добавить
        </Button>
      </form>
      {(add.isError || remove.isError) && <Alert tone="error">{errorText(add.error ?? remove.error)}</Alert>}
    </Card>
  )
}

function Subjects({ result }: { result: AdmissionResult }) {
  if (result.subjects.length === 0) return null
  return (
    <div className="table-wrap">
      <table className="table">
        <thead>
          <tr>
            <th scope="col">Предмет</th>
            <th scope="col">Твой балл</th>
            <th scope="col">Минимум</th>
          </tr>
        </thead>
        <tbody>
          {result.subjects.map((line) => (
            <tr key={`${scoreKey(line)}-${line.choice_group ?? ''}`}>
              <td>
                {subjectLabel(scoreKey(line))}
                {line.choice_group !== null && <span className="caption"> · на выбор</span>}
              </td>
              <td>
                {line.score === null ? (
                  <span className="muted">Нет балла</span>
                ) : (
                  <>
                    <strong>{line.score}</strong>
                    {line.basis && <span className="caption"> · {basisLabels[line.basis] ?? line.basis}</span>}
                  </>
                )}
              </td>
              <td>
                {line.min_score === null ? <span className="muted">Неизвестен</span> : line.min_score}
                {line.passes_minimum === false && (
                  <>
                    {' '}
                    <Badge tone="warning">Не пройден</Badge>
                  </>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

/** The count for one program: the total, last year's passing score with its year and the gap. No probabilities. */
function ProgramCard({ item, paidTuition }: { item: VariantAdmission; paidTuition: boolean }) {
  const { result } = item
  const note = rulesNote(result)
  const problems = problemTexts(result)
  return (
    <Card as="article" className="stack" aria-label={item.label}>
      <div>
        <h3>{item.label}</h3>
        {note && <p className="caption">{note}</p>}
      </div>
      <Subjects result={result} />
      {result.benefits.length > 0 && (
        <ul className="plain-list stack-sm">
          {result.benefits.map((benefit) => (
            <li key={benefit.outcome_id} className="caption">
              Льгота за олимпиаду{benefit.subject ? ` (${subjectLabel(benefit.subject).toLowerCase()})` : ''}: {benefitStateLabels[benefit.state]}
              {benefit.confirm_min_score !== null && benefit.state !== 'applied' && `, от ${benefit.confirm_min_score}`}
            </li>
          ))}
        </ul>
      )}
      <dl className="metric-list">
        <div className="metric">
          <dt>Твоя сумма</dt>
          <dd>
            {result.without_exams ? (
              <span className="metric-value">Без экзаменов</span>
            ) : result.total === null ? (
              <span className="muted">Неизвестна</span>
            ) : (
              <span className="metric-value">
                {result.total}
                {result.max_total_score ? ` из ${result.max_total_score}` : ''}
              </span>
            )}
            {result.extra_points > 0 && <span className="caption">Из них за достижения: {result.extra_points}</span>}
            {problems.map((problem) => (
              <span key={problem} className="caption">
                {problem}
              </span>
            ))}
          </dd>
        </div>
        {shownComparisons(result, paidTuition).map((comparison) => {
          const gap = gapView(comparison)
          return (
            <div key={comparison.funding} className="metric">
              <dt>{comparison.funding === 'paid' ? 'Платное' : 'Бюджет'}</dt>
              <dd>
                <span>{passingText(comparison)}</span>
                {gap.text && (
                  <span>
                    <Badge tone={gap.tone}>{gap.text}</Badge>
                  </span>
                )}
                {gap.reasons.map((reason) => (
                  <span key={reason} className="caption">
                    {reason}
                  </span>
                ))}
              </dd>
            </div>
          )
        })}
      </dl>
    </Card>
  )
}

function ScenarioResult({ scenario, paidTuition }: { scenario: WhatIf; paidTuition: boolean }) {
  return (
    <div className="stack-sm" aria-live="polite">
      <p>
        <strong>
          {subjectLabel(scoreKey(scenario))}: {scenario.score_before} → {scenario.score_after}
        </strong>{' '}
        ({formatSigned(scenario.delta)})
      </p>
      <ul className="diff-list">
        {scenario.variants.map((variant) => (
          <li key={variant.variant_id} className="diff-item">
            <strong>{variant.label}</strong>
            {shownComparisons(variant.after, paidTuition).map((after) => {
              const before = variant.before.comparisons.find((item) => item.funding === after.funding)
              const change = before ? gapChangeText(before, after) : null
              return (
                <div key={after.funding} className="caption">
                  {after.funding === 'paid' ? 'Платное' : 'Бюджет'}: {change ?? gapView(after).text ?? 'разрыв посчитать нельзя: нет суммы или проходного балла'}
                </div>
              )
            })}
            {problemTexts(variant.after).map((problem) => (
              <div key={problem} className="caption">
                {problem}
              </div>
            ))}
          </li>
        ))}
      </ul>
    </div>
  )
}

/** "What if": shift one score in steps of 5 and see every gap move. Reads only: nothing is saved anywhere. */
function Scenario({ results, paidTuition }: { results: AdmissionResult[]; paidTuition: boolean }) {
  const subjects = shiftableSubjects(results)
  const whatIf = useWhatIf()
  const [subject, setSubject] = useState('')
  const [delta, setDelta] = useState(-SHIFT_STEP)
  const chosen = subjects.includes(subject) ? subject : (subjects[0] ?? '')

  if (subjects.length === 0) {
    return (
      <Card className="stack-sm">
        <h3>Что если</h3>
        <p className="muted">Сценарий заработает, когда появится балл хотя бы по одному нужному предмету.</p>
      </Card>
    )
  }
  return (
    <Card className="stack">
      <div>
        <h3>Что если</h3>
        <p className="caption">Сдвинь балл по одному предмету и посмотри, как изменится разрыв. Это только расчёт: твои баллы и маршрут не меняются.</p>
      </div>
      <form
        className="score-form"
        onSubmit={(event) => {
          event.preventDefault()
          if (delta !== 0) whatIf.mutate({ ...splitScoreKey(chosen), delta })
        }}
      >
        <Select
          label="Предмет"
          value={chosen}
          onChange={(event) => {
            setSubject(event.target.value)
            whatIf.reset()
          }}
        >
          {subjects.map((code) => (
            <option key={code} value={code}>
              {subjectLabel(code)}
            </option>
          ))}
        </Select>
        <div className="stepper" role="group" aria-label="На сколько баллов сдвинуть">
          <Button aria-label="Меньше на 5" disabled={delta <= -MAX_SHIFT} onClick={() => setDelta(delta - SHIFT_STEP)}>
            <Minus size={18} aria-hidden />
          </Button>
          <output className="stepper-value">{formatSigned(delta)}</output>
          <Button aria-label="Больше на 5" disabled={delta >= MAX_SHIFT} onClick={() => setDelta(delta + SHIFT_STEP)}>
            <Plus size={18} aria-hidden />
          </Button>
        </div>
        <Button type="submit" variant="primary" loading={whatIf.isPending} disabled={delta === 0}>
          Посчитать
        </Button>
      </form>
      {whatIf.isError && <Alert tone="error">{errorText(whatIf.error)}</Alert>}
      {whatIf.data && <ScenarioResult scenario={whatIf.data} paidTuition={paidTuition} />}
    </Card>
  )
}

/**
 * Scores against last year's passing scores for every program of the goal.
 * The screen shows the numbers and the difference, each with its year, and never a chance of admission.
 */
export function Admission() {
  const goal = useGoal()
  const profile = useProfile()
  const admission = useAdmission()

  if (goal.isPending || admission.isPending) return <Spinner />
  if (goal.isError) return <LoadError error={goal.error} onRetry={() => void goal.refetch()} />
  if (admission.isError) return <LoadError error={admission.error} onRetry={() => void admission.refetch()} />
  if (!goal.data || goal.data.type !== 'university' || admission.data.length === 0) {
    return (
      <EmptyState title="Расчёт появится вместе с целью «поступить в вуз»" action={<Link to="/goal" className="btn btn-primary">К цели</Link>}>
        Здесь сравниваем твои баллы с проходными прошлого года по каждой выбранной программе.
      </EmptyState>
    )
  }

  const results = admission.data.map((item) => item.result)
  const paidTuition = profile.data?.paid_tuition ?? false
  return (
    <div className="stack-lg">
      <PageHeader title="Баллы и проходные" lead="Проходной балл прошлого года, твоя сумма и разница. Это не прогноз поступления: проходной каждый год меняется." />
      <DomainSampleNotice />
      <div className="two-cols">
        <Scores required={requiredSubjects(results)} />
        <Scenario results={results} paidTuition={paidTuition} />
      </div>
      <div className="admission-grid">
        {admission.data.map((item) => (
          <ProgramCard key={item.variant_id} item={item} paidTuition={paidTuition} />
        ))}
      </div>
    </div>
  )
}
