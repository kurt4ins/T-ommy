import { ArrowLeft } from 'lucide-react'
import type { FormEvent, ReactNode } from 'react'

import { Button } from '../../ui'

/**
 * One screen of a questionnaire in a white panel: a progress bar, a large question,
 * why it is asked, the answers and the buttons.
 */
export function QuizStep({
  step,
  total,
  title,
  why,
  children,
  onBack,
  submitLabel,
  canSubmit,
  loading = false,
  onSubmit,
}: {
  step: number
  total: number
  title: string
  why: string
  children: ReactNode
  onBack: (() => void) | null
  submitLabel: string
  canSubmit: boolean
  loading?: boolean
  onSubmit: () => void
}) {
  return (
    <section className="quiz-panel" aria-labelledby="quiz-title">
      <div
        className="quiz-progress-bar"
        role="progressbar"
        aria-label="Прогресс анкеты"
        aria-valuemin={1}
        aria-valuemax={total}
        aria-valuenow={step + 1}
        aria-valuetext={`Шаг ${step + 1} из ${total}`}
      >
        <span style={{ width: `${((step + 1) / total) * 100}%` }} />
      </div>
      <h1 id="quiz-title" className="quiz-title">
        {title}
      </h1>
      <p className="quiz-why">{why}</p>
      <form
        className="quiz-body"
        onSubmit={(event: FormEvent) => {
          event.preventDefault()
          if (canSubmit) onSubmit()
        }}
      >
        {children}
        <div className="quiz-actions">
          {onBack && (
            <Button variant="ghost" className="quiz-back" onClick={onBack}>
              <ArrowLeft size={18} aria-hidden /> Назад
            </Button>
          )}
          <Button type="submit" variant="primary" size="lg" disabled={!canSubmit} loading={loading}>
            {submitLabel}
          </Button>
        </div>
      </form>
    </section>
  )
}
