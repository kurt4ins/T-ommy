import { ArrowLeft } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'

import { useMe, useProfile, useSaveProfile } from '../api/hooks'
import type { Track } from '../api/types'
import { type Intent, readIntent, saveDraft } from '../features/onboarding/draft'
import { Wizard } from '../layout/Shell'
import { Alert, Button, Choice, Field } from '../ui'
import { errorText } from '../ui/errors'

const REGIONS = ['Москва', 'Санкт-Петербург', 'Московская область', 'Республика Татарстан', 'Новосибирская область', 'Свердловская область', 'Краснодарский край', 'Нижегородская область']
const HOURS = ['4', '6', '8', '12', '16'] as const
const STEPS = 4

interface Answers {
  track: Track | null
  grade: string | null
  region: string
  intent: Intent | null
  hours: string | null
  paidPrep: 'yes' | 'no' | null
  paidTuition: 'yes' | 'no' | null
}

/** One to two minutes before registration: only taps, one short text field. */
export function Onboarding() {
  const navigate = useNavigate()
  const me = useMe()
  const existing = useProfile(Boolean(me.data))
  const saveProfile = useSaveProfile()
  const [step, setStep] = useState(0)
  const [started, setStarted] = useState(false)
  const [answers, setAnswers] = useState<Answers>({ track: null, grade: null, region: '', intent: null, hours: null, paidPrep: null, paidTuition: null })

  // Someone who came to change their answers starts from what is saved.
  const [prefilled, setPrefilled] = useState(false)
  if (!prefilled && me.data && existing.data) {
    setPrefilled(true)
    setStarted(true)
    setAnswers({
      track: existing.data.track,
      grade: String(existing.data.grade),
      region: existing.data.region,
      intent: readIntent(),
      hours: (HOURS as readonly string[]).includes(String(existing.data.hours_per_week)) ? String(existing.data.hours_per_week) : null,
      paidPrep: existing.data.paid_prep ? 'yes' : 'no',
      paidTuition: existing.data.paid_tuition ? 'yes' : 'no',
    })
  }

  const set = (patch: Partial<Answers>) => setAnswers((current) => ({ ...current, ...patch }))
  const school = answers.track === 'school'
  const tuitionAsked = answers.intent !== 'internship' && school
  const complete = [
    answers.track !== null && answers.grade !== null && answers.region.trim().length > 1,
    answers.intent !== null,
    answers.hours !== null,
    answers.paidPrep !== null && (!tuitionAsked || answers.paidTuition !== null),
  ]

  if (!started) {
    return (
      <Wizard aside={!me.data && <Link to="/login">Войти</Link>}>
        <div className="stack-lg">
          <div className="hero">
            <h1>Маршрут к цели в ИТ</h1>
            <p>Покажем несколько путей к поступлению или стажировке, напомним о сроках и перестроим план, если что-то изменится.</p>
          </div>
          <p className="muted">Пара вопросов займёт около минуты. Писать почти ничего не нужно.</p>
          <Button variant="primary" size="lg" block onClick={() => setStarted(true)}>
            Начать
          </Button>
        </div>
      </Wizard>
    )
  }

  async function finish() {
    const draft = {
      intent: answers.intent!,
      profile: {
        track: answers.track!,
        grade: Number(answers.grade),
        region: answers.region.trim(),
        hours_per_week: Number(answers.hours),
        paid_prep: answers.paidPrep === 'yes',
        paid_tuition: tuitionAsked && answers.paidTuition === 'yes',
      },
    }
    saveDraft(draft)
    if (!me.data) {
      navigate('/register')
      return
    }
    await saveProfile.mutateAsync(draft.profile)
    navigate(existing.data ? '/profile' : '/achievements')
  }

  const grades = school ? ['8', '9', '10', '11'] : ['1', '2', '3', '4']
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
          <>
            <h2>Где ты учишься</h2>
            <Choice
              legend="Сейчас я"
              columns={2}
              value={answers.track}
              onChange={(track) => set({ track, grade: null, intent: null })}
              options={[
                { value: 'school', label: 'В школе' },
                { value: 'spo', label: 'В колледже', hint: 'Или техникуме' },
              ]}
            />
            {answers.track && (
              <Choice
                legend={school ? 'Класс' : 'Курс'}
                columns={4}
                value={answers.grade}
                onChange={(grade) => set({ grade })}
                options={grades.map((value) => ({ value, label: value }))}
              />
            )}
            <Field
              label="Регион"
              list="regions"
              value={answers.region}
              onChange={(event) => set({ region: event.target.value })}
              hint="От региона зависят олимпиады и очные занятия"
              autoComplete="address-level1"
            />
            <datalist id="regions">
              {REGIONS.map((region) => (
                <option key={region} value={region} />
              ))}
            </datalist>
          </>
        )}
        {step === 1 && (
          <>
            <h2>Какая у тебя цель</h2>
            <Choice
              legend="Хочу"
              value={answers.intent}
              onChange={(intent) => set({ intent })}
              options={[
                school
                  ? { value: 'university' as const, label: 'Поступить в вуз на ИТ-направление', hint: 'Выберешь до 4 вузов и программы в них' }
                  : { value: 'internship' as const, label: 'Попасть на стажировку или первую работу', hint: 'Выберешь стажировку из каталога' },
                { value: 'unknown' as const, label: 'Пока не знаю', hint: 'Покажем настоящие возможности и предложим цели по твоим реакциям' },
              ]}
            />
          </>
        )}
        {step === 2 && (
          <>
            <h2>Сколько времени есть в неделю</h2>
            <Choice
              legend="Часов в неделю на подготовку"
              columns={3}
              value={answers.hours}
              onChange={(hours) => set({ hours })}
              options={HOURS.map((value) => ({ value, label: value === '16' ? '16 и больше' : value }))}
            />
            <p className="muted">Это можно поменять позже. План не будет занимать больше, чем ты указал.</p>
          </>
        )}
        {step === 3 && (
          <>
            <h2>Про деньги</h2>
            <Choice
              legend="Подготовка"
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
            {saveProfile.isError && <Alert tone="error">{errorText(saveProfile.error)}</Alert>}
          </>
        )}
        <div className="wizard-actions">
          {step > 0 && (
            <Button onClick={() => setStep(step - 1)} aria-label="Назад">
              <ArrowLeft size={20} aria-hidden />
            </Button>
          )}
          <Button type="submit" variant="primary" disabled={!complete[step]} loading={saveProfile.isPending}>
            {step < STEPS - 1 ? 'Дальше' : me.data ? 'Сохранить' : 'К регистрации'}
          </Button>
        </div>
      </form>
    </Wizard>
  )
}
