import { ArrowLeft } from 'lucide-react'
import { Link, Navigate, useNavigate } from 'react-router-dom'

import { useMe, usePreview } from '../api/hooks'
import type { Opportunity, Preview } from '../api/types'
import { formatDate, plural } from '../domain/format'
import { kindLabels } from '../domain/labels'
import { daysUntil, type Intent, intentLabel, studyLabel } from '../domain/onboarding'
import { outcomeLines } from '../domain/opportunity'
import { readDraft } from '../features/onboarding/draft'
import { DomainSampleNotice, Wizard } from '../layout/Shell'
import { Alert, Badge, Button, Card, LoadError, Spinner } from '../ui'

function today(): string {
  const now = new Date()
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`
}

function deadlineText(deadline: string, from: string): string {
  const days = daysUntil(deadline, from)
  const left = days === 0 ? 'сегодня последний день' : `осталось ${days} ${plural(days, 'день', 'дня', 'дней')}`
  return `До ${formatDate(deadline)}, ${left}`
}

function DeadlineCard({ item, from }: { item: Opportunity; from: string }) {
  const gives = outcomeLines(item, undefined)
  return (
    <Card as="li" className="stack-sm" aria-label={item.title}>
      <div className="row-between">
        <Badge>{kindLabels[item.kind]}</Badge>
        <span className="caption">{item.organization_name}</span>
      </div>
      <h3>{item.title}</h3>
      {gives.length > 0 && <p className="caption">{gives.join(' · ')}</p>}
      <p>
        <strong>{deadlineText(item.deadline_on!, from)}</strong>
      </p>
      {item.url && (
        <a href={item.url} target="_blank" rel="noreferrer">
          Открыть источник
        </a>
      )}
    </Card>
  )
}

const DEADLINES_TITLE: Record<Intent, string> = {
  university: 'Ближайшие сроки: олимпиады и курсы',
  internship: 'Ближайшие сроки подачи заявок',
  college: 'Что скоро начинается для твоего класса',
}

function PreviewContent({ preview, intent, from }: { preview: Preview; intent: Intent; from: string }) {
  const programs = preview.programs
  return (
    <>
      {programs && programs.programs > 0 && (
        <section className="stack">
          <h2>
            {programs.programs} {plural(programs.programs, 'программа', 'программы', 'программ')} в {programs.universities}{' '}
            {plural(programs.universities, 'вузе', 'вузах', 'вузах')}
          </h2>
          <ul className="plain-list stack-sm">
            {programs.sample.map((program) => (
              <li key={program.id}>
                {program.name} <span className="caption">· {program.organization_name}</span>
              </li>
            ))}
          </ul>
          <p className="caption">После регистрации выберешь до четырёх вузов и программы в них, а мы покажем проходные баллы прошлого года.</p>
        </section>
      )}
      <section className="stack">
        <h2>{DEADLINES_TITLE[intent]}</h2>
        {preview.deadlines.length > 0 ? (
          <ul className="plain-list stack">
            {preview.deadlines.map((item) => (
              <DeadlineCard key={item.id} item={item} from={from} />
            ))}
          </ul>
        ) : (
          <p className="muted">Пока не нашли открытых сроков под эти ответы. Каталог обновляется сам, а маршрут учтёт новые сроки, как только они появятся.</p>
        )}
      </section>
    </>
  )
}

/** What the catalog has for the two answers: the reason to register comes before the registration. */
export function OnboardingPreview() {
  const navigate = useNavigate()
  const me = useMe()
  const draft = readDraft()
  const from = today()
  const preview = usePreview(draft && { track: draft.track, grade: draft.grade, intent: draft.intent, today: from })

  if (!draft) return <Navigate to="/start" replace />
  const signedIn = Boolean(me.data)

  return (
    <Wizard size="quiz" aside={!signedIn && <Link to="/login">Войти</Link>}>
      <div className="stack-lg">
        <div className="stack-sm">
          <h1>Вот с чего можно начать</h1>
          <p className="muted">
            {studyLabel(draft)} · {intentLabel(draft.intent)} · <Link to="/start">Изменить</Link>
          </p>
        </div>
        <DomainSampleNotice />
        {draft.intent === 'college' && (
          <Alert tone="info" title="Программ колледжей в каталоге пока нет">
            Начнём с возможностей для твоего класса: отмечай интересное, и по отметкам соберём маршрут.
          </Alert>
        )}
        {preview.isPending && <Spinner label="Ищем сроки и программы" />}
        {preview.isError && <LoadError error={preview.error} onRetry={() => void preview.refetch()} />}
        {preview.data && <PreviewContent preview={preview.data} intent={draft.intent} from={from} />}
        <Card className="stack">
          <h2>Соберём из этого маршрут</h2>
          <ul className="plain-list stack-sm">
            <li>Покажем 2–3 пути к цели с шагами по неделям</li>
            <li>Уложим план в то время, которое у тебя есть</li>
            <li>Напомним о сроках в Telegram или календаре и перестроим план, если что-то изменится</li>
          </ul>
          <p className="caption">Нужны только почта и пароль. Дальше спросим регион, время и бюджет, это ещё около минуты.</p>
          <div className="wizard-actions">
            <Button onClick={() => navigate('/start')} aria-label="Назад">
              <ArrowLeft size={20} aria-hidden />
            </Button>
            <Button variant="primary" size="lg" onClick={() => navigate(signedIn ? '/conditions' : '/register')}>
              Сохранить и построить маршрут
            </Button>
          </div>
        </Card>
      </div>
    </Wizard>
  )
}
