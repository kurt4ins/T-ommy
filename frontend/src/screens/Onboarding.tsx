import { ArrowRight, CalendarClock, Check, Clock, Flag, GraduationCap, Info, RefreshCw, Route as RouteIcon, Target, UserRound } from 'lucide-react'
import { type ReactNode, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'

import { useMe, useProfile } from '../api/hooks'
import type { Track } from '../api/types'
import {
  availableIntents,
  type Intent,
  intentOption,
  parseStudy,
  SCHOOL_GRADES,
  SPO_GRADUATE_GRADE,
  SPO_STAGES,
  spoStage,
  type Study,
  studyLabel,
  studyValue,
} from '../domain/onboarding'
import { QuizStep } from '../features/onboarding/QuizStep'
import { readDraft, saveDraft } from '../features/onboarding/draft'
import { Wizard } from '../layout/Shell'
import { Button, Choice } from '../ui'

const STEPS = 2

function MapCard({ icon, title, note, tone }: { icon: ReactNode; title: string; note: string; tone?: 'goal' | 'first' }) {
  return (
    <div className={`path-card${tone ? ` path-card-${tone}` : ''}`}>
      <span className="path-icon" aria-hidden>
        {icon}
      </span>
      <span>
        <b>{title}</b>
        <small>{note}</small>
      </span>
    </div>
  )
}

/** A drawn example of a route: what the person gets, shown before the first question. */
function PathExample() {
  return (
    <div className="path-map" role="img" aria-label="Пример маршрута: от 10 класса к поступлению в вуз через олимпиады, подготовку к ЕГЭ, курсы и проекты">
      <MapCard icon={<UserRound size={20} />} title="10 класс" note="Где ты сейчас" />
      <span className="path-link" aria-hidden />
      <MapCard icon={<Target size={20} />} title="Поступить в вуз на ИТ" note="Твоя цель" tone="goal" />
      <span className="path-link" aria-hidden />
      <div className="path-branches">
        <div className="path-branch">
          <span className="path-icon" aria-hidden>
            <Flag size={18} />
          </span>
          <b>Олимпиады</b>
          <small>Дают льготы</small>
        </div>
        <div className="path-branch">
          <span className="path-icon" aria-hidden>
            <GraduationCap size={18} />
          </span>
          <b>Подготовка к ЕГЭ</b>
          <small>По неделям</small>
        </div>
      </div>
      <span className="path-link" aria-hidden />
      <MapCard icon={<Check size={18} />} title="Первый шаг" note="Его можно начать уже сегодня" tone="first" />
    </div>
  )
}

function Landing({ onStart, signedIn }: { onStart: () => void; signedIn: boolean }) {
  return (
    <Wizard size="wide" aside={!signedIn && <Link to="/login">Войти</Link>}>
      <div className="landing">
        <section className="landing-main">
          <p className="landing-tag">
            <span aria-hidden /> Навигатор образования и карьеры
          </p>
          <h1>У каждого свой путь в ИТ</h1>
          <p className="landing-lead">Выбери вуз, колледж или стажировку. Соберём маршрут из конкретных шагов с учётом того, где ты сейчас.</p>
          <ul className="landing-benefits plain-list">
            <li>
              <RouteIcon size={22} aria-hidden />
              <b>Личный маршрут</b>
              <small>Понятные шаги к цели</small>
            </li>
            <li>
              <CalendarClock size={22} aria-hidden />
              <b>Сроки под контролем</b>
              <small>Напомним о дедлайнах</small>
            </li>
            <li>
              <RefreshCw size={22} aria-hidden />
              <b>Планы меняются</b>
              <small>Перестроим, прогресс останется</small>
            </li>
          </ul>
          <Button variant="primary" size="lg" block onClick={onStart}>
            Построить мой маршрут <ArrowRight size={20} aria-hidden />
          </Button>
          <p className="landing-safe">
            <Clock size={16} aria-hidden /> Два вопроса · Посмотреть можно без регистрации
          </p>
        </section>
        <aside className="landing-side">
          <div className="landing-side-head">
            <div>
              <p className="kicker">Так может выглядеть твой путь</p>
              <h2>От интереса до первой цели</h2>
            </div>
            <span className="tag">Пример</span>
          </div>
          <PathExample />
          <p className="landing-note">
            <Info size={18} aria-hidden />
            <span>Маршрут соберём из настоящих программ и сроков, когда ответишь на вопросы.</span>
          </p>
        </aside>
      </div>
    </Wizard>
  )
}

/**
 * Two screens before anything else: where the person studies and what they want.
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

  if (!started) return <Landing onStart={() => setStarted(true)} signedIn={signedIn} />

  // The goal is kept only while it is still offered for the chosen study.
  const offered = study ? availableIntents(study) : []
  const intentValue = intent && offered.includes(intent) ? intent : null
  const graduate = track === 'spo' && grade === SPO_GRADUATE_GRADE

  function finish() {
    if (!study || !intentValue) return
    saveDraft({ ...study, intent: intentValue })
    navigate(signedIn ? '/conditions' : '/start/preview')
  }

  return (
    <Wizard size="quiz" aside={!signedIn && <Link to="/login">Войти</Link>}>
      {step === 0 && (
        <QuizStep
          step={0}
          total={STEPS}
          title="Где ты сейчас учишься?"
          why="От этого зависят цели, олимпиады и сроки, которые тебе подходят."
          onBack={null}
          submitLabel="Дальше"
          canSubmit={study !== null}
          onSubmit={() => setStep(1)}
        >
          <div className="stack-sm">
            <Choice
              legend="Сейчас я учусь"
              marks
              value={graduate ? null : track}
              onChange={(value) => {
                if (value !== track || graduate) {
                  setTrack(value)
                  setGrade(null)
                }
              }}
              options={[
                { value: 'school' as const, label: 'В школе' },
                { value: 'spo' as const, label: 'В колледже или техникуме' },
              ]}
            />
            <button type="button" className="link-btn quiz-graduate" aria-pressed={graduate} onClick={() => setStudy({ track: 'spo', grade: SPO_GRADUATE_GRADE })}>
              {graduate && <Check size={16} aria-hidden />}Я уже окончил колледж
            </button>
          </div>
          {track === 'school' && (
            <Choice
              legend="В каком классе?"
              columns={4}
              value={grade === null ? null : String(grade)}
              onChange={(value) => setGrade(Number(value))}
              options={SCHOOL_GRADES.map((value) => ({ value: String(value), label: studyLabel({ track: 'school', grade: value }) }))}
            />
          )}
          {track === 'spo' && !graduate && (
            <Choice
              legend="На каком курсе?"
              marks
              value={grade === null ? null : spoStage(grade)}
              onChange={(value) => setGrade(SPO_STAGES.find((stage) => stage.value === value)!.grade)}
              options={SPO_STAGES.map(({ value, label }) => ({ value, label }))}
            />
          )}
        </QuizStep>
      )}
      {step === 1 && study && (
        <QuizStep
          step={1}
          total={STEPS}
          title="Чего ты хочешь достичь?"
          why="Выбери цель. Под неё подберём программы и сроки, а поменять её можно в любой момент."
          onBack={() => setStep(0)}
          submitLabel={signedIn ? 'Дальше' : 'Показать, что есть'}
          canSubmit={intentValue !== null}
          onSubmit={finish}
        >
          <Choice
            legend="Цель"
            marks
            value={intentValue}
            onChange={setIntent}
            options={offered.map((value) => ({ value, ...intentOption(value, study.track) }))}
          />
        </QuizStep>
      )}
    </Wizard>
  )
}
