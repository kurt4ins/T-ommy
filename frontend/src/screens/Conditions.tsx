import { ArrowLeft } from 'lucide-react'
import { type ReactNode, useState } from 'react'
import { Navigate, useLocation, useNavigate } from 'react-router-dom'

import { useMe, useProfile, useSaveProfile } from '../api/hooks'
import { HOURS, hoursOption, parseStudy, REGIONS, regionValid, studyValue } from '../domain/onboarding'
import { useAutoAdvance } from '../features/onboarding/autoAdvance'
import { clearDraft, readDraft } from '../features/onboarding/draft'
import { Wizard } from '../layout/Shell'
import { Alert, Button, Choice, Field, LoadError, Spinner } from '../ui'
import { errorText } from '../ui/errors'

const STEPS = 3
const OTHER = 'other'

interface Answers {
  region: string
  /** One of REGIONS, or OTHER while the region is typed by hand. */
  regionChoice: string | null
  hours: string | null
  paidPrep: 'yes' | 'no' | null
  paidTuition: 'yes' | 'no' | null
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
 * Right after registration (or when the answers are changed): the conditions the plan must fit.
 * Saves the whole profile at once, together with the two answers given before registration.
 */
export function Conditions() {
  const navigate = useNavigate()
  const location = useLocation()
  const me = useMe()
  const existing = useProfile(Boolean(me.data))
  const save = useSaveProfile()
  const [step, setStep] = useState(0)
  const [answers, setAnswers] = useState<Answers | null>(null)
  const advance = useAutoAdvance<null>(() => setStep((current) => Math.min(current + 1, STEPS - 1)))

  if (me.isPending || (me.data && existing.isPending)) return <Spinner />
  if (me.isError) return <LoadError error={me.error} onRetry={() => void me.refetch()} />
  if (!me.data) return <Navigate to="/login" replace state={{ from: location.pathname }} />
  if (existing.isError) return <LoadError error={existing.error} onRetry={() => void existing.refetch()} />

  const draft = readDraft()
  const profile = existing.data
  const study = draft ?? (profile && parseStudy(studyValue(profile)))
  if (!study) return <Navigate to="/start" replace />

  if (answers === null) {
    const known = profile && (REGIONS as readonly string[]).includes(profile.region)
    setAnswers({
      region: profile?.region ?? '',
      regionChoice: profile ? (known ? profile.region : OTHER) : null,
      hours: profile ? hoursOption(profile.hours_per_week) : null,
      paidPrep: profile ? (profile.paid_prep ? 'yes' : 'no') : null,
      paidTuition: profile ? (profile.paid_tuition ? 'yes' : 'no') : null,
    })
    return null
  }

  const set = (patch: Partial<Answers>) => setAnswers({ ...answers, ...patch })
  const intent = draft?.intent ?? null
  const tuitionAsked = study.track === 'school' && intent !== 'internship'
  const complete = [
    regionValid(answers.region),
    answers.hours !== null,
    answers.paidPrep !== null && (!tuitionAsked || answers.paidTuition !== null),
  ]

  async function finish() {
    if (!answers || !study) return
    await save.mutateAsync({
      // Fields this screen does not ask about stay as they were.
      format: profile?.format,
      prep_budget_monthly: profile?.prep_budget_monthly,
      track: study.track,
      grade: study.grade,
      region: answers.region.trim(),
      hours_per_week: Number(answers.hours),
      paid_prep: answers.paidPrep === 'yes',
      paid_tuition: tuitionAsked && answers.paidTuition === 'yes',
    })
    clearDraft()
    navigate(profile ? '/profile' : '/achievements')
  }

  return (
    <Wizard
      aside={
        <div className="steps-dots" role="img" aria-label={`Шаг ${step + 1} из ${STEPS}`}>
          {Array.from({ length: STEPS }, (_, index) => (
            <span key={index} className={index <= step ? 'is-done' : undefined} />
          ))}
        </div>
      }
    >
      <form
        className="stack-lg"
        onSubmit={(event) => {
          event.preventDefault()
          if (!complete[step]) return
          if (step < STEPS - 1) setStep(step + 1)
          else void finish()
        }}
      >
        {step === 0 && (
          <Question title="В каком ты регионе" why="От региона зависят региональные олимпиады и очные занятия рядом с домом.">
            <div {...advance.wrapperProps}>
              <Choice
                legend="Регион"
                columns={2}
                value={answers.regionChoice}
                onChange={(choice) => {
                  set(choice === OTHER ? { regionChoice: OTHER, region: '' } : { regionChoice: choice, region: choice })
                  // A region from the list is the whole answer; another one still has to be typed.
                  if (choice !== OTHER) advance.chosen(null)
                }}
                options={[...REGIONS.map((region) => ({ value: region as string, label: region })), { value: OTHER, label: 'Другой регион' }]}
              />
            </div>
            {answers.regionChoice === OTHER && (
              <Field label="Название региона" value={answers.region} onChange={(event) => set({ region: event.target.value })} autoComplete="address-level1" autoFocus />
            )}
          </Question>
        )}
        {step === 1 && (
          <Question title="Сколько времени есть в неделю" why="План не займёт больше. Число можно поменять в любой момент, и маршрут перестроится.">
            <div {...advance.wrapperProps}>
              <Choice
                legend="Часов в неделю на подготовку"
                value={answers.hours}
                onChange={(hours) => {
                  set({ hours })
                  advance.chosen(null)
                }}
                options={HOURS.map((option) => ({ ...option }))}
              />
            </div>
          </Question>
        )}
        {step === 2 && (
          <Question title="Про деньги" why="Чтобы не предлагать то, что тебе не подходит. Бесплатных путей в каталоге много.">
            <Choice
              legend="Подготовка"
              columns={2}
              value={answers.paidPrep}
              onChange={(paidPrep) => set({ paidPrep })}
              options={[
                { value: 'no', label: 'Только бесплатная' },
                { value: 'yes', label: 'Готов платить за курсы' },
              ]}
            />
            {tuitionAsked && (
              <Choice
                legend="Рассматриваешь платное обучение в вузе?"
                columns={2}
                value={answers.paidTuition}
                onChange={(paidTuition) => set({ paidTuition })}
                options={[
                  { value: 'no', label: 'Нет, только бюджет' },
                  { value: 'yes', label: 'Да', hint: 'Покажем оба пути рядом' },
                ]}
              />
            )}
            {save.isError && <Alert tone="error">{errorText(save.error)}</Alert>}
          </Question>
        )}
        <div className="wizard-actions">
          {step > 0 && (
            <Button onClick={() => setStep(step - 1)} aria-label="Назад">
              <ArrowLeft size={20} aria-hidden />
            </Button>
          )}
          <Button type="submit" variant="primary" disabled={!complete[step]} loading={save.isPending}>
            {step < STEPS - 1 ? 'Дальше' : 'Сохранить'}
          </Button>
        </div>
      </form>
    </Wizard>
  )
}
