import { Minus, Plus, X } from 'lucide-react'
import { type CSSProperties, useId, useState } from 'react'

import { useExamScoreActions, useExamScores } from '../../api/hooks'
import type { ExamScore, ExamScoreKind } from '../../api/types'
import { formatDate } from '../../domain/format'
import { examScoreKindLabels, subjectCodes, subjectLabel } from '../../domain/labels'
import { Alert, Card, InfoTip, LoadError, Segmented, Select, Spinner } from '../../ui'
import { errorText } from '../../ui/errors'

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
export function Scores({ required }: { required: string[] }) {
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
          <h2 className="row heading-tip">
            Твой прогноз по экзаменам
            <InfoTip label="Про проходные баллы">Проходной балл каждый год меняется, а правила приёма нового года публикуются позже.</InfoTip>
          </h2>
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
