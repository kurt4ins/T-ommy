import { Award, CalendarDays, Copy, LogOut, Pencil, RefreshCw, Route as RouteIcon, Send } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'

import {
  useAuthActions,
  useCalendarUrl,
  useGoal,
  useMe,
  useNotificationSettings,
  useProfile,
  useRotateCalendarUrl,
  useSaveNotificationSettings,
  useTelegramActions,
  useTelegramBot,
} from '../api/hooks'
import type { QuietHours } from '../api/types'
import { backend } from '../api/index'
import { formatHours } from '../domain/format'
import { hoursRangeLabel, studyLabel } from '../domain/onboarding'
import { DomainSampleNotice } from '../layout/Shell'
import { Alert, Badge, Button, Card, Checkbox, Field, LoadError, PageHeader, SampleDataNotice, Spinner } from '../ui'
import { errorText } from '../ui/errors'

/** What the server uses until the person saves their own. */
const DEFAULT_QUIET_HOURS: QuietHours = { from: '22:00', to: '08:00' }
const TIME = /^([01]\d|2[0-3]):[0-5]\d$/

function TelegramCard() {
  const me = useMe()
  const bot = useTelegramBot()
  const { createCode, unlink } = useTelegramActions()
  const linked = me.data?.telegram_linked ?? false
  const code = createCode.data?.code
  // The server tells how to reach the bot. Without a bot on the server a code would lead nowhere.
  const configured = bot.data?.configured ?? false
  const link = code && bot.data?.link_template ? bot.data.link_template.replace('{code}', code) : null
  const username = bot.data?.username
  return (
    <Card className="stack">
      <div className="row-between">
        <h3 className="row">
          <Send size={20} aria-hidden />
          Telegram
        </h3>
        <Badge tone={linked ? 'success' : 'neutral'}>{linked ? 'Привязан' : 'Не привязан'}</Badge>
      </div>
      <p className="muted">Бот напомнит о дедлайне за 7 дней и за день, пришлёт недельную сводку и сразу сообщит, если условия изменились.</p>
      {backend.mocked.accounts && <SampleDataNotice />}
      {linked ? (
        <Button variant="danger" loading={unlink.isPending} onClick={() => unlink.mutate()}>
          Отвязать
        </Button>
      ) : code ? (
        <div className="stack-sm">
          <p>
            {link ? (
              <>
                Открой <a href={link} target="_blank" rel="noreferrer">бота{username ? ` @${username}` : ''}</a> и нажми «Запустить». Или отправь ему команду:
              </>
            ) : (
              'Отправь боту Т-Навигатора команду:'
            )}
          </p>
          <span className="code">/start {code}</span>
          <p className="caption">Код одноразовый и действует недолго. После привязки нажми «Проверить привязку».</p>
          <Button loading={me.isFetching} onClick={() => void me.refetch()}>
            Проверить привязку
          </Button>
        </div>
      ) : bot.isPending ? (
        <Spinner />
      ) : bot.isError ? (
        <LoadError error={bot.error} onRetry={() => void bot.refetch()} />
      ) : configured ? (
        <Button variant="primary" loading={createCode.isPending} onClick={() => createCode.mutate()}>
          Привязать Telegram
        </Button>
      ) : (
        <Alert tone="warning">Бот на этом сервере пока не настроен, поэтому привязать Telegram нельзя. Дедлайны можно получать через календарь.</Alert>
      )}
      {(createCode.isError || unlink.isError) && <Alert tone="error">{errorText(createCode.error ?? unlink.error)}</Alert>}
    </Card>
  )
}

function CalendarCard() {
  const calendar = useCalendarUrl()
  const rotate = useRotateCalendarUrl()
  const [copied, setCopied] = useState<boolean | null>(null)
  return (
    <Card className="stack">
      <h3 className="row">
        <CalendarDays size={20} aria-hidden />
        Календарь
      </h3>
      <p className="muted">Личная ссылка-подписка: добавь её в свой календарь, и дедлайны появятся там сами. Календарь обновляется с задержкой до суток, поэтому срочное дублируем в Telegram.</p>
      <DomainSampleNotice />
      {calendar.isPending && <Spinner />}
      {calendar.isError && <LoadError error={calendar.error} onRetry={() => void calendar.refetch()} />}
      {calendar.data && (
        <>
          <span className="code">{calendar.data}</span>
          <div className="row">
            <Button
              onClick={() =>
                navigator.clipboard.writeText(calendar.data).then(
                  () => setCopied(true),
                  () => setCopied(false),
                )
              }
            >
              <Copy size={18} aria-hidden />
              Скопировать ссылку
            </Button>
            <span role="status" className="caption">
              {copied === true && 'Ссылка скопирована'}
              {copied === false && 'Не получилось скопировать. Выдели ссылку вручную'}
            </span>
          </div>
          <p className="caption">Ссылка секретная: по ней виден твой план. Не делись ей.</p>
          <div className="row">
            <Button
              size="sm"
              variant="ghost"
              loading={rotate.isPending}
              onClick={() => {
                setCopied(null)
                rotate.mutate()
              }}
            >
              <RefreshCw size={16} aria-hidden />
              Выдать новую ссылку
            </Button>
            <span role="status" className="caption">
              {rotate.isSuccess && 'Ссылка заменена. Прежняя больше не работает: добавь в календарь новую'}
            </span>
          </div>
          {rotate.isError && <Alert tone="error">{errorText(rotate.error)}</Alert>}
        </>
      )}
    </Card>
  )
}

/** Quiet hours as two times. Saved when both are valid; the time zone is the server's (Moscow). */
function QuietHoursFields({ value, disabled, onSave }: { value: QuietHours; disabled: boolean; onSave: (value: QuietHours) => void }) {
  const [from, setFrom] = useState(value.from)
  const [to, setTo] = useState(value.to)
  const valid = TIME.test(from) && TIME.test(to) && from !== to
  const changed = from !== value.from || to !== value.to
  return (
    <div className="row quiet-hours">
      <Field label="С" type="time" value={from} onChange={(event) => setFrom(event.target.value)} disabled={disabled} />
      <Field label="До" type="time" value={to} onChange={(event) => setTo(event.target.value)} disabled={disabled} />
      <Button size="sm" disabled={!valid || !changed || disabled} onClick={() => onSave({ from, to })} style={{ alignSelf: 'flex-end' }}>
        Сохранить
      </Button>
    </div>
  )
}

function NotificationsCard() {
  const settings = useNotificationSettings()
  const save = useSaveNotificationSettings()
  if (settings.isPending) return <Spinner />
  if (settings.isError) return <LoadError error={settings.error} onRetry={() => void settings.refetch()} />
  const value = settings.data
  const quiet = value.quiet_hours
  return (
    <Card className="stack">
      <h3>Уведомления</h3>
      <DomainSampleNotice />
      <div>
        <Checkbox label="Напоминания о дедлайнах: за 7 дней и за день" checked={value.deadline_reminders} disabled={save.isPending} onChange={(event) => save.mutate({ ...value, deadline_reminders: event.target.checked })} />
        <Checkbox label="Недельная сводка" checked={value.weekly_digest} disabled={save.isPending} onChange={(event) => save.mutate({ ...value, weekly_digest: event.target.checked })} />
        <Checkbox
          label={quiet ? `Не беспокоить с ${quiet.from} до ${quiet.to}` : 'Не беспокоить ночью'}
          checked={quiet !== null}
          disabled={save.isPending}
          onChange={(event) => save.mutate({ ...value, quiet_hours: event.target.checked ? DEFAULT_QUIET_HOURS : null })}
        />
      </div>
      {quiet && (
        <>
          <QuietHoursFields key={`${quiet.from}-${quiet.to}`} value={quiet} disabled={save.isPending} onSave={(quiet_hours) => save.mutate({ ...value, quiet_hours })} />
          <p className="caption">Время московское. В тихие часы бот молчит, а накопившееся пришлёт после них.</p>
        </>
      )}
      {save.isError && <Alert tone="error">{errorText(save.error)}</Alert>}
    </Card>
  )
}

function moneyText(paidPrep: boolean, paidTuition: boolean, school: boolean): string {
  const prep = paidPrep ? 'Готов платить за курсы' : 'Только бесплатные возможности'
  return school ? `${prep}, ${paidTuition ? 'платное обучение рассматриваю' : 'вуз только на бюджет'}` : prep
}

/** The prototype's profile: who the person is on the left, the goal, time and money on the right, the rest below. */
export function Profile() {
  const navigate = useNavigate()
  const me = useMe()
  const profile = useProfile()
  const goal = useGoal()
  const { logout } = useAuthActions()
  const value = profile.data
  const email = me.data?.email ?? ''
  return (
    <>
      <PageHeader title="Профиль" lead="Настрой цель и ограничения. Изменения плана требуют твоего подтверждения." />
      {logout.isError && <Alert tone="error">{errorText(logout.error)}</Alert>}
      <DomainSampleNotice />
      {profile.isPending && <Spinner />}
      {profile.isError && <LoadError error={profile.error} onRetry={() => void profile.refetch()} />}
      <div className="grid2">
        <section className="card stack">
          <div className="row">
            <span className="avatar avatar-lg" aria-hidden>
              {email.slice(0, 1).toUpperCase()}
            </span>
            <div>
              <h2 className="profile-name">{email}</h2>
              <small className="muted">{value ? `${studyLabel(value)} · ${value.region}` : 'Анкета ещё не заполнена'}</small>
            </div>
          </div>
          {value && (
            <dl className="metric-list">
              <div className="metric">
                <dt>Где ты учишься</dt>
                <dd>{studyLabel(value)}</dd>
              </div>
              <div className="metric">
                <dt>Регион</dt>
                <dd>{value.region}</dd>
              </div>
            </dl>
          )}
          <Link to="/start" className="btn btn-primary">
            <Pencil size={18} aria-hidden /> {value ? 'Изменить анкету' : 'Заполнить анкету'}
          </Link>
          <Button variant="outline" loading={logout.isPending} onClick={() => logout.mutate(undefined, { onSuccess: () => navigate('/login') })}>
            <LogOut size={18} aria-hidden /> Выйти
          </Button>
        </section>
        <section className="card stack">
          <h2>Твои предпочтения</h2>
          <div className="subtle">
            <small className="muted">Цель</small>
            <h3>{goal.data?.title ?? 'Пока не выбрана'}</h3>
            <Link to="/goal" className="textbtn">
              <Pencil size={16} aria-hidden /> Изменить
            </Link>
          </div>
          <div className="subtle">
            <small className="muted">Свободное время</small>
            <div className="score">{value ? `${value.hours_per_week} ч / нед.` : '—'}</div>
            {value && <small className="muted">{hoursRangeLabel(value.hours_per_week) ?? formatHours(value.hours_per_week)} в неделю</small>}
            <Link to="/conditions" className="textbtn">
              <Pencil size={16} aria-hidden /> Настроить
            </Link>
          </div>
          <div className="subtle">
            <small className="muted">Бюджет на обучение</small>
            <h3>{value ? moneyText(value.paid_prep, value.paid_tuition, value.track === 'school') : 'Пока не задан'}</h3>
            <Link to="/conditions" className="textbtn">
              <Pencil size={16} aria-hidden /> Изменить
            </Link>
          </div>
          <div className="divider" />
          <Link to="/achievements" className="btn btn-outline">
            <Award size={18} aria-hidden /> Достижения
          </Link>
          <Link to="/goal" className="btn btn-outline">
            <RouteIcon size={18} aria-hidden /> Начать новый маршрут
          </Link>
        </section>
      </div>
      <div className="section-title">
        <h2>Напоминания</h2>
      </div>
      <div className="grid3 reminders-grid">
        <TelegramCard />
        <CalendarCard />
        <NotificationsCard />
      </div>
    </>
  )
}
