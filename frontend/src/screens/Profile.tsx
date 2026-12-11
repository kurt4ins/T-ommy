import { CalendarDays, Copy, Send } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'

import {
  useAuthActions,
  useCalendarUrl,
  useMe,
  useNotificationSettings,
  useProfile,
  useSaveNotificationSettings,
  useTelegramActions,
} from '../api/hooks'
import { backend } from '../api/index'
import { formatHours } from '../domain/format'
import { DomainSampleNotice } from '../layout/Shell'
import { Alert, Badge, Button, Card, Checkbox, LoadError, PageHeader, SampleDataNotice, Spinner } from '../ui'
import { errorText } from '../ui/errors'

const BOT = import.meta.env.VITE_TELEGRAM_BOT as string | undefined
const QUIET_HOURS = '22:00-08:00'

function TelegramCard() {
  const me = useMe()
  const { createCode, unlink } = useTelegramActions()
  const linked = me.data?.telegram_linked ?? false
  const code = createCode.data?.code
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
            {BOT ? (
              <>
                Открой <a href={`https://t.me/${BOT}?start=${code}`} target="_blank" rel="noreferrer">бота @{BOT}</a> и нажми «Запустить». Или отправь ему команду:
              </>
            ) : (
              'Отправь боту Т-Навигатора команду:'
            )}
          </p>
          <span className="code">/start {code}</span>
          <p className="caption">Код действует 15 минут. После привязки обнови страницу.</p>
          <Button onClick={() => void me.refetch()}>Проверить привязку</Button>
        </div>
      ) : (
        <Button variant="primary" loading={createCode.isPending} onClick={() => createCode.mutate()}>
          Привязать Telegram
        </Button>
      )}
      {(createCode.isError || unlink.isError) && <Alert tone="error">{errorText(createCode.error ?? unlink.error)}</Alert>}
    </Card>
  )
}

function CalendarCard() {
  const calendar = useCalendarUrl()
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
        </>
      )}
    </Card>
  )
}

function NotificationsCard() {
  const settings = useNotificationSettings()
  const save = useSaveNotificationSettings()
  if (settings.isPending) return <Spinner />
  if (settings.isError) return <LoadError error={settings.error} onRetry={() => void settings.refetch()} />
  const value = settings.data
  return (
    <Card className="stack">
      <h3>Уведомления</h3>
      <DomainSampleNotice />
      <div>
        <Checkbox label="Напоминания о дедлайнах: за 7 дней и за день" checked={value.deadline_reminders} disabled={save.isPending} onChange={(event) => save.mutate({ ...value, deadline_reminders: event.target.checked })} />
        <Checkbox label="Недельная сводка" checked={value.weekly_digest} disabled={save.isPending} onChange={(event) => save.mutate({ ...value, weekly_digest: event.target.checked })} />
        <Checkbox label="Не беспокоить с 22:00 до 08:00" checked={value.quiet_hours !== null} disabled={save.isPending} onChange={(event) => save.mutate({ ...value, quiet_hours: event.target.checked ? QUIET_HOURS : null })} />
      </div>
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
            <dd>{formatHours(value.hours_per_week)} в неделю</dd>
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
