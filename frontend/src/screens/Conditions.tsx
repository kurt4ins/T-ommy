import { useState } from 'react'
import { Navigate, useLocation, useNavigate } from 'react-router-dom'

import { useMe, useProfile, useSaveProfile } from '../api/hooks'
import { HOURS, hoursOption, parseStudy, studyValue } from '../domain/onboarding'
import { knownRegion } from '../domain/regions'
import { useAutoAdvance } from '../features/onboarding/autoAdvance'
import { QuizStep } from '../features/onboarding/QuizStep'
import { RegionPicker } from '../features/onboarding/RegionPicker'
import { clearDraft, readDraft } from '../features/onboarding/draft'
import { Wizard } from '../layout/Shell'
import { Alert, Choice, LoadError, Spinner } from '../ui'
import { errorText } from '../ui/errors'

const STEPS = 3

interface Answers {
  /** A region of the list. An old answer typed by hand that matches none is asked again. */
  region: string | null
  /** Ready to study or work in another city. Asked of everyone, also of those who answered before it was asked. */
  relocate: 'yes' | 'no' | null
  hours: string | null
  paidPrep: 'yes' | 'no' | null
  paidTuition: 'yes' | 'no' | null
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
    setAnswers({
      region: profile ? knownRegion(profile.region) : null,
      relocate: profile?.ready_to_relocate == null ? null : profile.ready_to_relocate ? 'yes' : 'no',
      hours: profile ? hoursOption(profile.hours_per_week) : null,
      paidPrep: profile ? (profile.paid_prep ? 'yes' : 'no') : null,
      paidTuition: profile ? (profile.paid_tuition ? 'yes' : 'no') : null,
    })
    return null
  }

  const set = (patch: Partial<Answers>) => setAnswers({ ...answers, ...patch })
  const intent = draft?.intent ?? null
  // Paid tuition is a question about a university.
  const tuitionAsked = intent ? intent === 'university' : study.track === 'school'
  const complete = [
    answers.region !== null && answers.relocate !== null,
    answers.hours !== null,
    answers.paidPrep !== null && (!tuitionAsked || answers.paidTuition !== null),
  ]

  async function finish() {
    if (!answers?.region || !study) return
    await save.mutateAsync({
      // Fields this screen does not ask about stay as they were.
      format: profile?.format,
      prep_budget_monthly: profile?.prep_budget_monthly,
      track: study.track,
      grade: study.grade,
      region: answers.region,
      ready_to_relocate: answers.relocate === 'yes',
      hours_per_week: Number(answers.hours),
      paid_prep: answers.paidPrep === 'yes',
      paid_tuition: tuitionAsked && answers.paidTuition === 'yes',
    })
    clearDraft()
    // A screen that sent the person here to change an answer gets them back.
    const returnTo = (location.state as { returnTo?: unknown } | null)?.returnTo
    if (profile && typeof returnTo === 'string') navigate(returnTo)
    else navigate(profile ? '/profile' : '/achievements', { state: { onboarding: !profile } })
  }

  const screens = [
    {
      title: 'В каком ты регионе?',
      why: 'От этого зависят очные стажировки и курсы, которые мы предложим, и региональные олимпиады.',
      body: (
        <div className="stack" {...advance.wrapperProps}>
          <RegionPicker value={answers.region} onChange={(region) => set({ region })} />
          <Choice
            legend="Готов учиться или стажироваться в другом городе?"
            marks
            value={answers.relocate}
            onChange={(relocate) => {
              set({ relocate })
              if (answers.region !== null) advance.chosen(null)
            }}
            options={[
              { value: 'yes', label: 'Да, готов переехать', hint: 'Покажем очные курсы и стажировки в других регионах' },
              { value: 'no', label: 'Нет, только в своём регионе', hint: 'Очное — рядом с домом, остальное онлайн' },
            ]}
          />
        </div>
      ),
    },
    {
      title: 'Сколько времени есть в неделю?',
      why: 'План не займёт больше. Ответ можно поменять в любой момент, и маршрут перестроится.',
      body: (
        <div {...advance.wrapperProps}>
          <Choice
            legend="Часов в неделю на подготовку"
            marks
            value={answers.hours}
            onChange={(hours) => {
              set({ hours })
              advance.chosen(null)
            }}
            options={HOURS.map(({ value, label, hint }) => ({ value, label, hint }))}
          />
        </div>
      ),
    },
    {
      title: 'Финансы',
      why: 'Чтобы не предлагать то, что тебе не подходит. Бесплатных путей в каталоге много.',
      body: (
        <>
          <Choice
            legend="Подготовка"
            marks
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
              marks
              value={answers.paidTuition}
              onChange={(paidTuition) => set({ paidTuition })}
              options={[
                { value: 'no', label: 'Нет, только бюджет' },
                { value: 'yes', label: 'Да', hint: 'Покажем оба пути рядом' },
              ]}
            />
          )}
          {save.isError && <Alert tone="error">{errorText(save.error)}</Alert>}
        </>
      ),
    },
  ]
  const screen = screens[step]!

  return (
    <Wizard size="quiz">
      <QuizStep
        step={step}
        total={STEPS}
        title={screen.title}
        why={screen.why}
        onBack={step > 0 ? () => setStep(step - 1) : null}
        submitLabel={step < STEPS - 1 ? 'Дальше' : 'Сохранить'}
        canSubmit={complete[step] ?? false}
        loading={save.isPending}
        onSubmit={() => (step < STEPS - 1 ? setStep(step + 1) : void finish())}
      >
        {screen.body}
      </QuizStep>
    </Wizard>
  )
}
