import { Info, Layers, Minus, Plus, X } from 'lucide-react'
import { type CSSProperties, useId, useState } from 'react'
import { Link } from 'react-router-dom'

import { useAdmission, useExamScoreActions, useExamScores, useGoal, useProfile, useWhatIf } from '../api/hooks'
import type { AdmissionResult, ExamScore, ExamScoreKind, FundingComparison, VariantAdmission, WhatIf } from '../api/types'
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
import { formatDate, formatSigned, plural } from '../domain/format'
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
          <h2>Твой прогноз по экзаменам</h2>
          <p className="muted">Введи число или подвинь ползунок. В расчёт идёт итоговый балл, если его нет, то прогноз, а потом самый свежий пробный.</p>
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
      <div className="notice">
        <Info size={20} aria-hidden />
        <div>
          <b>Проходные прошлых лет, не прогноз зачисления</b>
          <p>Проходной балл каждый год меняется, а правила приёма нового года публикуются позже. Неизвестные минимумы не дают оснований обещать поступление.</p>
        </div>
      </div>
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

/** The gap as the prototype's badge: "+12 к ориентиру" in green, "−8 к ориентиру" in red, or what is missing. */
function GapBadge({ result, comparison }: { result: AdmissionResult; comparison: FundingComparison | undefined }) {
  if (result.subjects.some((line) => line.passes_minimum === false)) return <Badge tone="error">Ниже предметного минимума</Badge>
  if (comparison?.verdict === 'without_exams' || result.without_exams) return <Badge tone="success">Без экзаменов</Badge>
  if (!comparison || comparison.gap === null) return <Badge>Нужна проверка</Badge>
  return <Badge tone={comparison.gap >= 0 ? 'success' : 'error'}>{`${formatSigned(comparison.gap)} к ориентиру`}</Badge>
}

/** One program of the goal as the prototype's portfolio card: the total, last year's passing score and the gap; the details fold out. */
function ProgramCard({ item, main, paidTuition }: { item: VariantAdmission; main: boolean; paidTuition: boolean }) {
  const { result } = item
  const note = rulesNote(result)
  const problems = problemTexts(result)
  const comparisons = shownComparisons(result, paidTuition)
  const first = comparisons[0]
  const [university, ...rest] = item.label.split(' · ')
  return (
    <Card as="article" className="program-card" aria-label={item.label}>
      <div className="row-between">
        <span className="brandicon" aria-hidden>
          {(university ?? item.label).slice(0, 2)}
        </span>
        <Badge tone={main ? 'brand' : 'neutral'}>{main ? 'Основная цель' : 'Альтернатива'}</Badge>
      </div>
      <div>
        <h3>{rest.join(' · ') || item.label}</h3>
        <small className="muted">{university}</small>
      </div>
      <div className="row-between program-scores">
        <div>
          <div className="score">{result.without_exams ? '—' : (result.total ?? '—')}</div>
          <small className="muted">Твой расчёт</small>
        </div>
        <div>
          <div className="score">{first?.passing_score ?? '—'}</div>
          <small className="muted">Ориентир {first?.passing_year ?? ''}</small>
        </div>
        <GapBadge result={result} comparison={first} />
      </div>
      <small className="muted">
        {note ?? 'Условия приёма нового года нужно проверить'}
        {problems.length > 0 && ` · ${problems.join(' · ')}`}
      </small>
      <details className="program-details">
        <summary>Условия</summary>
        <div className="stack">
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
          {result.extra_points > 0 && <p className="caption">Из суммы за достижения: {result.extra_points}</p>}
          <dl className="metric-list">
            {comparisons.map((comparison) => {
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
        </div>
      </details>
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
        <h3>Сдвинь один балл</h3>
        <p className="muted">Сценарий заработает, когда появится балл хотя бы по одному нужному предмету.</p>
      </Card>
    )
  }
  return (
    <Card className="stack">
      <div>
        <h3>Сдвинь один балл</h3>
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
 * Scores against last year's passing scores for every program of the goal, laid out as the prototype's admission page.
 * The screen shows the numbers and the difference, each with its year, and never a chance of admission.
 */
export function Admission() {
  const goal = useGoal()
  const profile = useProfile()
  const admission = useAdmission()

  const header = <PageHeader title="Поступление" lead="Сравни программы цели и проверь, как изменение баллов повлияет на выбор." action={<Link to="/goal" className="btn btn-outline"><Layers size={18} aria-hidden /> Изменить программы</Link>} />
  if (goal.isPending || admission.isPending) return <Spinner />
  if (goal.isError) return <LoadError error={goal.error} onRetry={() => void goal.refetch()} />
  if (admission.isError) return <LoadError error={admission.error} onRetry={() => void admission.refetch()} />
  if (!goal.data || goal.data.type !== 'university' || admission.data.length === 0) {
    return (
      <>
        {header}
        <EmptyState title="Расчёт появится вместе с целью «поступить в вуз»" action={<Link to="/goal" className="btn btn-primary">К цели</Link>}>
          Здесь сравниваем твои баллы с проходными прошлого года по каждой выбранной программе.
        </EmptyState>
      </>
    )
  }

  const results = admission.data.map((item) => item.result)
  const paidTuition = profile.data?.paid_tuition ?? false
  const count = admission.data.length
  return (
    <>
      {header}
      <DomainSampleNotice />
      <Scores required={requiredSubjects(results)} />
      <div className="section-title">
        <h2>
          Твоя цель <span className="muted">{count} {plural(count, 'программа', 'программы', 'программ')}</span>
        </h2>
        <Link to="/goal" className="textbtn">
          <Plus size={18} aria-hidden /> Добавить программы
        </Link>
      </div>
      <div className="grid2">
        {admission.data.map((item, index) => (
          <ProgramCard key={item.variant_id} item={item} main={index === 0} paidTuition={paidTuition} />
        ))}
      </div>
      <div className="section-title">
        <h2>Что, если изменятся баллы?</h2>
      </div>
      <Scenario results={results} paidTuition={paidTuition} />
    </>
  )
}
