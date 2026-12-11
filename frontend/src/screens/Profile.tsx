import { CalendarDays, Copy, RefreshCw, Send } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'

import {
  useAuthActions,
  useCalendarUrl,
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
import { hoursRangeLabel } from '../domain/onboarding'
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

function AnswersCard() {
  const profile = useProfile()
  if (profile.isPending) return <Spinner />
  if (profile.isError) return <LoadError error={profile.error} onRetry={() => void profile.refetch()} />
  const value = profile.data
  return (
    <Card className="stack">
      <div className="row-between">
        <h3>О тебе</h3>
        <Link to="/start">{value ? 'Изменить' : 'Заполнить'}</Link>
      </div>
      <DomainSampleNotice />
      {value ? (
        <dl className="metric-list">
          <div className="metric">
            <dt>Учёба</dt>
            <dd>{value.track === 'school' ? `Школа, ${value.grade} класс` : `Колледж, ${value.grade} курс`}</dd>
          </div>
          <div className="metric">
            <dt>Регион</dt>
            <dd>{value.region}</dd>
          </div>
          <div className="metric">
            <dt>Время</dt>
            <dd>{hoursRangeLabel(value.hours_per_week) ?? formatHours(value.hours_per_week)} в неделю</dd>
          </div>
          <div className="metric">
            <dt>Деньги</dt>
            <dd>
              {[
                value.paid_prep ? 'Готов платить за курсы' : 'Только бесплатная подготовка',
                value.track === 'school' ? (value.paid_tuition ? 'платное обучение рассматриваю' : 'только бюджет') : null,
              ]
                .filter(Boolean)
                .join(', ')}
            </dd>
          </div>
        </dl>
      ) : (
        <p className="muted">Ответы онбординга ещё не сохранены.</p>
      )}
      <div className="row">
        <Link to="/achievements" className="btn btn-sm">
          Достижения
        </Link>
        <Link to="/goal" className="btn btn-sm">
          Цель
        </Link>
        <Link to="/admission" className="btn btn-sm">
          Баллы и проходные
        </Link>
      </div>
    </Card>
  )
}

export function Profile() {
  const navigate = useNavigate()
  const me = useMe()
  const { logout } = useAuthActions()
  return (
    <div className="stack-lg">
      <PageHeader
        title="Профиль"
        lead={me.data?.email}
        action={
          <Button loading={logout.isPending} onClick={() => logout.mutate(undefined, { onSuccess: () => navigate('/login') })}>
            Выйти
          </Button>
        }
      />
      {logout.isError && <Alert tone="error">{errorText(logout.error)}</Alert>}
      <div className="two-cols">
        <div className="stack">
          <AnswersCard />
          <NotificationsCard />
        </div>
        <div className="stack">
          <TelegramCard />
          <CalendarCard />
        </div>
      </div>
    </div>
  )
}
