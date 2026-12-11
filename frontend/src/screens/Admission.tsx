import { Minus, Plus, X } from 'lucide-react'
import { type CSSProperties, useId, useState } from 'react'
import { Link } from 'react-router-dom'

import { useAdmission, useExamScoreActions, useExamScores, useGoal, useProfile, useWhatIf } from '../api/hooks'
import type { AdmissionResult, ExamScore, ExamScoreKind, VariantAdmission, WhatIf } from '../api/types'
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
import { Alert, Badge, Button, Card, EmptyState, LoadError, PageHeader, Segmented, Select, Spinner } from '../ui'
import { errorText } from '../ui/errors'

const SHIFT_STEP = 5
const MAX_SHIFT = 100

const SCORE_MAX = 100

function clampScore(value: number): number {
  return Math.min(SCORE_MAX, Math.max(0, Math.round(value)))
}

/** The record a box shows: the newest of this subject and kind. */
function currentScore(records: ExamScore[], subject: string, kind: ExamScoreKind): ExamScore | null {
  const own = records.filter((item) => item.subject === subject && item.kind === kind)
  if (own.length === 0) return null
  return own.reduce((latest, item) => ((item.taken_on ?? '') >= (latest.taken_on ?? '') ? item : latest))
}

/**
 * One subject: the score is typed as a number or set with the slider, and saved when the person lets go.
 * `onSave` is called only with a whole number from 0 to 100 that differs from the saved one.
 */
function ScoreBox({ subject, saved, busy, onSave }: { subject: string; saved: number | null; busy: boolean; onSave: (score: number) => void }) {
  const id = useId()
  const name = subjectLabel(subject)
  // What is on the screen while the person edits; null means "show the saved score".
  const [draft, setDraft] = useState<string | null>(null)
  const text = draft ?? (saved === null ? '' : String(saved))
  const number = text === '' ? null : Number(text)
  const valid = number !== null && Number.isInteger(number) && number >= 0 && number <= SCORE_MAX
  const shown = valid ? number : (saved ?? 0)

  function commit(value: number | null = valid ? number : null) {
    if (value === null || value === saved) return setDraft(null)
    // The typed number stays on the screen while it is being saved.
    setDraft(String(value))
    onSave(value)
  }
  const step = (by: number) => commit(clampScore(shown + by))

  return (
    <div className="score-box">
      <label htmlFor={id} className="score-box-label">
        {name}
      </label>
      <div className="score-box-row">
        <button type="button" className="score-step" aria-label={`${name}: меньше на 1`} disabled={busy || shown <= 0} onClick={() => step(-1)}>
          <Minus size={16} aria-hidden />
        </button>
        <input
          id={id}
          className="score-input"
          type="number"
          inputMode="numeric"
          min={0}
          max={SCORE_MAX}
          step={1}
          placeholder="—"
          value={text}
          aria-invalid={draft !== null && draft !== '' && !valid ? true : undefined}
          onChange={(event) => setDraft(event.target.value)}
          onBlur={() => commit()}
          onKeyDown={(event) => {
            if (event.key === 'Enter') {
              event.preventDefault()
              commit()
            }
          }}
        />
        <button type="button" className="score-step" aria-label={`${name}: больше на 1`} disabled={busy || shown >= SCORE_MAX} onClick={() => step(1)}>
          <Plus size={16} aria-hidden />
        </button>
      </div>
      <input
        className="range"
        type="range"
        min={0}
        max={SCORE_MAX}
        step={1}
        value={shown}
        aria-label={`${name}: ползунок`}
        style={{ '--range-fill': `${shown}%` } as CSSProperties}
        onChange={(event) => setDraft(event.target.value)}
        onPointerUp={() => commit()}
        onKeyUp={() => commit()}
        onBlur={() => commit()}
      />
    </div>
  )
}

/** The person's exam scores. Trial, predicted and final scores are kept apart: a forecast never replaces a fact. */
function Scores({ required }: { required: string[] }) {
  const scores = useExamScores()
  const { add, remove } = useExamScoreActions()
  const [kind, setKind] = useState<ExamScoreKind>('predicted')
  const [added, setAdded] = useState<string[]>([])
  const records = scores.data ?? []
  // Subjects the goal's programs ask for go first, then the ones that already have a score or were added by hand.
  const shown = [...new Set([...required, ...records.map((item) => item.subject), ...added])]
  const rest = subjectCodes.filter((code) => !shown.includes(code))

  async function save(subject: string, score: number) {
    // A forecast and a final score are one number each; trial exams are kept all, the newest counts.
    const replaced = kind === 'trial' ? [] : records.filter((item) => item.subject === subject && item.kind === kind)
    try {
      await add.mutateAsync({ subject, kind, score })
      await Promise.all(replaced.map((item) => remove.mutateAsync(item.id)))
    } catch {
      // shown from the mutation state
    }
  }

  return (
    <Card className="stack">
      <div className="row-between">
        <div>
          <h3>Твои баллы</h3>
          <p className="caption">Введи число или подвинь ползунок. В расчёт идёт итоговый балл, если его нет, то прогноз, а потом самый свежий пробный.</p>
        </div>
        <Segmented
          label="Какой балл"
          value={kind}
          onChange={setKind}
          options={(Object.keys(examScoreKindLabels) as ExamScoreKind[]).map((value) => ({ value, label: examScoreKindLabels[value] }))}
        />
      </div>
      {scores.isPending && <Spinner />}
      {scores.isError && <LoadError error={scores.error} onRetry={() => void scores.refetch()} />}
      {scores.data && (
        <div className="score-grid">
          {shown.map((subject) => (
            <ScoreBox
              key={`${subject}-${kind}`}
              subject={subject}
              saved={currentScore(records, subject, kind)?.score ?? null}
              busy={add.isPending || remove.isPending}
              onSave={(score) => void save(subject, score)}
            />
          ))}
        </div>
      )}
      {scores.data && rest.length > 0 && (
        <Select
          label="Добавить предмет"
          value=""
          onChange={(event) => {
            if (event.target.value) setAdded([...added, event.target.value])
          }}
        >
          <option value="">Выбери предмет</option>
          {rest.map((code) => (
            <option key={code} value={code}>
              {subjectLabel(code)}
            </option>
          ))}
        </Select>
      )}
      {(add.isError || remove.isError) && <Alert tone="error">{errorText(add.error ?? remove.error)}</Alert>}
      {records.length > 0 && (
        <details className="score-records">
          <summary>Все сохранённые баллы: {records.length}</summary>
          <ul className="option-list">
            {records.map((item) => (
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
        </details>
      )}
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
      <Scores required={requiredSubjects(results)} />
      <Scenario results={results} paidTuition={paidTuition} />
      <div className="admission-grid">
        {admission.data.map((item) => (
          <ProgramCard key={item.variant_id} item={item} paidTuition={paidTuition} />
        ))}
      </div>
    </div>
  )
}
