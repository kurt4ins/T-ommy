import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'

import { useMe, useProfile } from '../api/hooks'
import type { Track } from '../api/types'
import {
  goalIntent,
  type Intent,
  parseStudy,
  SCHOOL_GRADES,
  SPO_YEARS,
  type Study,
  studyValue,
} from '../domain/onboarding'
import { useAutoAdvance } from '../features/onboarding/autoAdvance'
import { QuizStep } from '../features/onboarding/QuizStep'
import { readDraft, saveDraft } from '../features/onboarding/draft'
import { Wizard } from '../layout/Shell'
import { Button, Choice } from '../ui'

const STEPS = 3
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
  const [track, setTrack] = useState<Track | null>(null)
  const [grade, setGrade] = useState<number | null>(null)
  const study: Study | null = track && grade ? { track, grade } : null
  const setStudy = (value: Study | null) => {
    setTrack(value?.track ?? null)
    setGrade(value?.grade ?? null)
  }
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

  const trackAdvance = useAutoAdvance<null>(() => setStep(1))
  const gradeAdvance = useAutoAdvance<null>(() => setStep(2))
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

  const grades: readonly number[] = track === 'spo' ? SPO_YEARS : SCHOOL_GRADES
  // The intent is offered for the chosen track; the answer is kept only while it still fits.
  const goal = study ? goalIntent(study.track) : null
  const intentValue = intent === 'unknown' || intent === goal ? intent : null

  return (
    <Wizard aside={!signedIn && <Link to="/login">Войти</Link>}>
      {step === 0 && (
        <QuizStep
          step={0}
          total={STEPS}
          title="Где ты сейчас учишься?"
          why="От этого зависят цели, олимпиады и сроки, которые тебе подходят."
          onBack={null}
          submitLabel="Дальше"
          canSubmit={track !== null}
          onSubmit={() => setStep(1)}
        >
          <div {...trackAdvance.wrapperProps}>
            <Choice
              legend="Сейчас я учусь"
              marks
              value={track}
              onChange={(value) => {
                if (value !== track) {
                  setTrack(value)
                  setGrade(null)
                }
                trackAdvance.chosen(null)
              }}
              options={[
                { value: 'school' as const, label: 'В школе' },
                { value: 'spo' as const, label: 'В колледже или техникуме' },
              ]}
            />
          </div>
        </QuizStep>
      )}
      {step === 1 && track && (
        <QuizStep
          step={1}
          total={STEPS}
          title={track === 'school' ? 'В каком ты классе?' : 'На каком ты курсе?'}
          why={track === 'school' ? 'От класса зависят олимпиады, курсы и сроки поступления.' : 'От курса зависят стажировки и сроки подачи заявок.'}
          onBack={() => setStep(0)}
          submitLabel="Дальше"
          canSubmit={grade !== null}
          onSubmit={() => setStep(2)}
        >
          <div {...gradeAdvance.wrapperProps}>
            <Choice
              legend={track === 'school' ? 'Класс' : 'Курс'}
              columns={2}
              marks
              value={grade === null ? null : String(grade)}
              onChange={(value) => {
                setGrade(Number(value))
                gradeAdvance.chosen(null)
              }}
              options={grades.map((value) => ({ value: String(value), label: track === 'school' ? `${value} класс` : `${value} курс` }))}
            />
          </div>
        </QuizStep>
      )}
      {step === 2 && study && (
        <QuizStep
          step={2}
          total={STEPS}
          title="Чего хочешь добиться?"
          why="Под цель подберём программы и сроки. Если пока не знаешь, это нормально: начнём с ленты возможностей."
          onBack={() => setStep(1)}
          submitLabel={signedIn ? 'Дальше' : 'Показать, что есть'}
          canSubmit={intentValue !== null}
          onSubmit={() => finish(intentValue)}
        >
          <div {...intentAdvance.wrapperProps}>
            <Choice
              legend="Цель"
              marks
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
        </QuizStep>
      )}
    </Wizard>
  )
}
