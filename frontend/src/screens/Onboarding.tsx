import { ArrowLeft } from 'lucide-react'
import { type ReactNode, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'

import { useMe, useProfile } from '../api/hooks'
import {
  goalIntent,
  type Intent,
  parseStudy,
  SCHOOL_GRADES,
  SPO_YEARS,
  type Study,
  studyLabel,
  studyValue,
} from '../domain/onboarding'
import { useAutoAdvance } from '../features/onboarding/autoAdvance'
import { readDraft, saveDraft } from '../features/onboarding/draft'
import { Wizard } from '../layout/Shell'
import { Button, Choice } from '../ui'

const STEPS = 2
function Dots({ step }: { step: number }) {
  return (
    <div className="steps-dots" role="img" aria-label={`Шаг ${step + 1} из ${STEPS}`}>
      {Array.from({ length: STEPS }, (_, index) => (
        <span key={index} className={index <= step ? 'is-done' : undefined} />
      ))}
    </div>
  )
}

function Question({ title, why, children }: { title: string; why: string; children: ReactNode }) {
  return (
    <>
      <div>
        <h2>{title}</h2>
        <p className="muted">{why}</p>
      </div>
      {children}
    </>
  )
}

/**
 * Two taps before anything else: who the person is and what they want.
 * Then the preview of the catalog for these answers; region, time and money are asked after registration.
 */
export function Onboarding() {
  const navigate = useNavigate()
  const me = useMe()
  const signedIn = Boolean(me.data)
  const existing = useProfile(signedIn)
  const [started, setStarted] = useState(false)
  const [step, setStep] = useState(0)
  const [study, setStudy] = useState<Study | null>(null)
  const [intent, setIntent] = useState<Intent | null>(null)

  // Whoever comes back starts from what they answered: the saved profile or the draft of this browser.
  const [prefilled, setPrefilled] = useState(false)
  if (!prefilled && !me.isPending && (!signedIn || !existing.isPending)) {
    setPrefilled(true)
    const draft = readDraft()
    if (draft) {
      setStudy({ track: draft.track, grade: draft.grade })
      setIntent(draft.intent)
    } else if (existing.data) {
      setStudy(parseStudy(studyValue(existing.data)))
    }
    if (signedIn && existing.data) setStarted(true)
  }

  function finish(chosenIntent: Intent | null = intent) {
    if (!study || !chosenIntent) return
    saveDraft({ ...study, intent: chosenIntent })
    navigate(signedIn ? '/conditions' : '/start/preview')
  }

  const studyAdvance = useAutoAdvance<null>(() => setStep(1))
  const intentAdvance = useAutoAdvance<Intent>((value) => finish(value))

  if (!started) {
    return (
      <Wizard aside={!signedIn && <Link to="/login">Войти</Link>}>
        <div className="stack-lg">
          <div className="hero">
            <h1>Маршрут к цели в ИТ</h1>
            <p>Покажем несколько путей к поступлению или стажировке, напомним о сроках и перестроим план, если что-то изменится.</p>
          </div>
          <p className="muted">Два вопроса, и сразу покажем ближайшие сроки и программы под твою цель. Регистрация не нужна, чтобы посмотреть.</p>
          <Button variant="primary" size="lg" block onClick={() => setStarted(true)}>
            Начать
          </Button>
        </div>
      </Wizard>
    )
  }

  const studyGroups = [
    { legend: 'Школа', options: SCHOOL_GRADES.map((grade) => ({ value: studyValue({ track: 'school', grade }), label: studyLabel({ track: 'school', grade }) })) },
    { legend: 'Колледж или техникум', options: SPO_YEARS.map((grade) => ({ value: studyValue({ track: 'spo', grade }), label: `${grade} курс` })) },
  ]
  // The intent is offered for the chosen track; the answer is kept only while it still fits.
  const goal = study ? goalIntent(study.track) : null
  const intentValue = intent === 'unknown' || intent === goal ? intent : null

  return (
    <Wizard aside={<Dots step={step} />}>
      <form
        className="stack-lg"
        onSubmit={(event) => {
          event.preventDefault()
          if (step === 0 && study) setStep(1)
          else if (step === 1) finish(intentValue)
        }}
      >
        {step === 0 && (
          <Question title="Где ты сейчас учишься" why="От класса или курса зависят олимпиады, курсы и сроки, которые тебе подходят.">
            <div className="stack" {...studyAdvance.wrapperProps}>
              {studyGroups.map((group) => (
                <Choice
                  key={group.legend}
                  legend={group.legend}
                  columns={4}
                  value={study ? studyValue(study) : null}
                  onChange={(value) => {
                    setStudy(parseStudy(value))
                    studyAdvance.chosen(null)
                  }}
                  options={group.options}
                />
              ))}
            </div>
          </Question>
        )}
        {step === 1 && study && (
          <Question title="Чего хочешь добиться" why="Под цель подберём программы и сроки. Если пока не знаешь, это нормально: начнём с ленты возможностей.">
            <div {...intentAdvance.wrapperProps}>
              <Choice
                legend="Цель"
                value={intentValue}
                onChange={(value) => {
                  setIntent(value)
                  intentAdvance.chosen(value)
                }}
                options={[
                  goal === 'university'
                    ? { value: 'university' as const, label: 'Поступить в вуз на ИТ-направление', hint: 'Покажем программы и олимпиады, которые дают льготы' }
                    : { value: 'internship' as const, label: 'Попасть на стажировку или первую работу', hint: 'Покажем стажировки и сроки подачи заявок' },
                  { value: 'unknown' as const, label: 'Пока не знаю', hint: 'Покажем, что есть для твоего класса, и поможем выбрать' },
                ]}
              />
            </div>
          </Question>
        )}
        <div className="wizard-actions">
          {step > 0 && (
            <Button onClick={() => setStep(step - 1)} aria-label="Назад">
              <ArrowLeft size={20} aria-hidden />
            </Button>
          )}
          <Button type="submit" variant="primary" disabled={step === 0 ? !study : !intentValue}>
            {step === 0 ? 'Дальше' : signedIn ? 'Дальше' : 'Показать, что есть'}
          </Button>
        </div>
      </form>
    </Wizard>
  )
}
