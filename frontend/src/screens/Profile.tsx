import { Check, ChevronRight, Send } from 'lucide-react'
import { type ReactNode, useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'

import {
  useAchievements,
  useAuthActions,
  useGoal,
  useMe,
  useNotificationSettings,
  useProfile,
  useSaveNotificationSettings,
  useTelegramActions,
  useTelegramBot,
} from '../api/hooks'
import type { QuietHours } from '../api/types'
import { backend } from '../api/index'
import { formatHours } from '../domain/format'
import { hoursRangeLabel, studyLabel } from '../domain/onboarding'
import { CalendarPanel } from '../features/calendar/CalendarButton'
import { useCalendarMark } from '../features/calendar/subscription'
import { DomainSampleNotice } from '../layout/Shell'
import { Alert, Button, LoadError, PageHeader, SampleDataNotice, Spinner, Switch } from '../ui'
import { errorText } from '../ui/errors'

/** What the server uses until the person saves their own. */
/** How often the page asks whether the bot has linked the account. */
const LINK_CHECK_MS = 3000
const DEFAULT_QUIET_HOURS: QuietHours = { from: '22:00', to: '08:00' }
const TIME = /^([01]\d|2[0-3]):[0-5]\d$/

/**
 * One line of a settings list, as settings screens usually draw it: the name on the left (a short note under it
 * when needed), the current value in grey on the right, then a chevron for a link or a control.
 */
function SettingRow({ title, caption, value, to, action, children }: { title: string; caption?: ReactNode; value?: ReactNode; to?: string; action?: ReactNode; children?: ReactNode }) {
  const body = (
    <>
      <span className="grow setting-text">
        <span className="setting-title">{title}</span>
        {caption && <small>{caption}</small>}
      </span>
      {value && <span className="setting-value">{value}</span>}
      {to ? <ChevronRight size={18} aria-hidden className="setting-chevron" /> : action}
    </>
  )
  return (
    <li className="setting">
      {to ? (
        <Link to={to} className="setting-row setting-link">
          {body}
        </Link>
      ) : (
        <div className="setting-row">{body}</div>
      )}
      {children && <div className="setting-more">{children}</div>}
    </li>
  )
}

function TelegramRow() {
  const me = useMe()
  const bot = useTelegramBot()
  const { createCode, unlink } = useTelegramActions()
  const linked = me.data?.telegram_linked ?? false
  const code = createCode.data?.code
  // The server tells how to reach the bot. Without a bot on the server a code would lead nowhere.
  const configured = bot.data?.configured ?? false
  const link = code && bot.data?.link_template ? bot.data.link_template.replace('{code}', code) : null
  const username = bot.data?.username
  const expiresAt = createCode.data?.expires_at
  const { refetch } = me

  // The bot links the account when the person presses "Start"; the page notices by itself while the code is valid.
  useEffect(() => {
    if (!code || linked || !expiresAt) return
    const until = Date.parse(expiresAt)
    const timer = window.setInterval(() => {
      if (Date.now() > until) window.clearInterval(timer)
      else void refetch()
    }, LINK_CHECK_MS)
    return () => window.clearInterval(timer)
  }, [code, linked, expiresAt, refetch])
  const action = linked ? (
    <button type="button" className="textbtn" disabled={unlink.isPending} onClick={() => unlink.mutate()}>
      Отключить
    </button>
  ) : code || bot.isPending || !configured ? null : (
    <button type="button" className="textbtn" disabled={createCode.isPending} onClick={() => createCode.mutate()}>
      Подключить
    </button>
  )
  const value = linked ? (
    <span className="setting-on">
      <Check size={14} aria-hidden /> Подключён
    </span>
  ) : code ? (
    'Ждём нажатия «Запустить»'
  ) : null
  const more =
    !linked && code ? (
      <div className="stack-sm">
        {link ? (
          <>
            <a className="btn btn-primary btn-sm tg-open" href={link} target="_blank" rel="noreferrer">
              <Send size={16} aria-hidden /> Открыть Telegram
            </a>
            <p className="caption">В Telegram нажми «Запустить» внизу экрана. Здесь всё подтвердится само.</p>
            <details className="tg-fallback">
              <summary>Не открывается?</summary>
              <p className="caption">
                Найди в Telegram бота{username ? ` @${username}` : ''} и отправь ему: <span className="code">/start {code}</span>. Код действует недолго.
              </p>
            </details>
          </>
        ) : (
          <p className="caption">
            Отправь боту команду <span className="code">/start {code}</span>. Код действует недолго, привязка подтвердится сама.
          </p>
        )}
      </div>
    ) : bot.isError ? (
      <LoadError error={bot.error} onRetry={() => void bot.refetch()} />
    ) : !linked && bot.data && !configured ? (
      <p className="caption">Бот на этом сервере пока не настроен, поэтому подключить Telegram нельзя. Дедлайны можно получать через календарь.</p>
    ) : (createCode.isError || unlink.isError) ? (
      <Alert tone="error">{errorText(createCode.error ?? unlink.error)}</Alert>
    ) : null
  return (
    <SettingRow title="Telegram" caption={linked ? undefined : 'Напоминания и сводка приходят в бота'} value={value} action={action}>
      {backend.mocked.accounts && more ? <SampleDataNotice /> : null}
      {more}
    </SettingRow>
  )
}

function CalendarRow({ userId }: { userId: string }) {
  const [state, mark] = useCalendarMark(userId)
  const [open, setOpen] = useState(false)
  return (
    <SettingRow
      title="Календарь"
      caption={state === 'connected' ? undefined : 'Дедлайны маршрута в твоём календаре'}
      value={
        state === 'connected' ? (
          <span className="setting-on">
            <Check size={14} aria-hidden /> Подключён
          </span>
        ) : null
      }
      action={
        <button
          type="button"
          className="textbtn"
          aria-expanded={open}
          onClick={() => {
            if (state === 'new') mark('seen')
            setOpen(!open)
          }}
        >
          {open ? 'Свернуть' : state === 'connected' ? 'Настроить' : 'Подключить'}
        </button>
      }
    >
      {open && <CalendarPanel inline state={state} onMark={mark} />}
    </SettingRow>
  )
}

/** Every half hour of the day in 24-hour form, and the saved time if it falls between them. */
function timeOptions(current: string): string[] {
  const times = Array.from({ length: 48 }, (_, index) => `${String(Math.floor(index / 2)).padStart(2, '0')}:${index % 2 ? '30' : '00'}`)
  return times.includes(current) ? times : [...times, current].sort()
}

/** Quiet hours as two times in 24-hour form, saved as soon as one changes. The time zone is the server's (Moscow). */
function QuietHoursFields({ value, disabled, onSave }: { value: QuietHours; disabled: boolean; onSave: (value: QuietHours) => void }) {
  const pick = (from: string, to: string) => {
    if (TIME.test(from) && TIME.test(to) && from !== to) onSave({ from, to })
  }
  const select = (label: string, current: string, other: string, onPick: (time: string) => void) => (
    <select className="time-select" aria-label={label} value={current} disabled={disabled} onChange={(event) => onPick(event.target.value)}>
      {timeOptions(current).map((time) => (
        <option key={time} value={time} disabled={time === other}>
          {time}
        </option>
      ))}
    </select>
  )
  return (
    <div className="quiet-hours">
      <span>с</span>
      {select('Тихие часы с', value.from, value.to, (time) => pick(time, value.to))}
      <span>до</span>
      {select('Тихие часы до', value.to, value.from, (time) => pick(value.from, time))}
      <span className="muted">по Москве</span>
    </div>
  )
}

/** What the bot sends, as switches in the same list as Telegram and the calendar. */
function NotificationSettings() {
  const settings = useNotificationSettings()
  const save = useSaveNotificationSettings()
  if (settings.isPending) return <Spinner />
  if (settings.isError) return <LoadError error={settings.error} onRetry={() => void settings.refetch()} />
  const value = settings.data
  const quiet = value.quiet_hours
  return (
    <>
      <div className="settings-label">Что присылать</div>
      <ul className="settings">
        <SettingRow
          title="Дедлайны"
          caption="За 7 дней и за день"
          action={<Switch label="Напоминания о дедлайнах" checked={value.deadline_reminders} disabled={save.isPending} onChange={(on) => save.mutate({ ...value, deadline_reminders: on })} />}
        />
        <SettingRow
          title="Сводка за неделю"
          caption="Шаги на неделю и ближайшие дедлайны"
          action={<Switch label="Сводка за неделю" checked={value.weekly_digest} disabled={save.isPending} onChange={(on) => save.mutate({ ...value, weekly_digest: on })} />}
        />
        <SettingRow
          title="Тихие часы"
          caption={quiet ? 'В это время бот молчит, а накопившееся пришлёт после' : 'Бот пишет в любое время'}
          action={<Switch label="Тихие часы" checked={quiet !== null} disabled={save.isPending} onChange={(on) => save.mutate({ ...value, quiet_hours: on ? DEFAULT_QUIET_HOURS : null })} />}
        >
          {quiet && <QuietHoursFields value={quiet} disabled={save.isPending} onSave={(quiet_hours) => save.mutate({ ...value, quiet_hours })} />}
        </SettingRow>
      </ul>
      {save.isError && <Alert tone="error">{errorText(save.error)}</Alert>}
    </>
  )
}

/** Money in a few words, to fit on the right of a settings row. */
function moneyShort(paidPrep: boolean, paidTuition: boolean, school: boolean): string {
  const prep = paidPrep ? 'Курсы платно' : 'Только бесплатно'
  return school ? `${prep}, ${paidTuition ? 'вуз и платно' : 'вуз на бюджет'}` : prep
}

/** The answer about moving, short: a missing one is asked for, since the questionnaire requires it now. */
function relocationShort(ready: boolean | null): string {
  if (ready === null) return 'ответь про переезд'
  return ready ? 'готов к переезду' : 'без переезда'
}

/**
 * The profile as a settings page: who the person is on top, then two short lists. The left one is about the route
 * (goal, time, money, achievements), the right one about reminders (Telegram, calendar, what to send).
 * Every line says its current value and opens the place where it changes.
 */
export function Profile() {
  const navigate = useNavigate()
  const me = useMe()
  const profile = useProfile()
  const goal = useGoal()
  const achievements = useAchievements()
  const { logout } = useAuthActions()
  const value = profile.data
  const email = me.data?.email ?? ''
  const achieved = achievements.data?.length ?? 0
  return (
    <>
      <PageHeader title="Профиль" />
      {logout.isError && <Alert tone="error">{errorText(logout.error)}</Alert>}
      <DomainSampleNotice />
      {profile.isPending && <Spinner />}
      {profile.isError && <LoadError error={profile.error} onRetry={() => void profile.refetch()} />}
      <section className="card profile-hero">
        <span className="avatar avatar-lg" aria-hidden>
          {email.slice(0, 1).toUpperCase()}
        </span>
        <div className="grow">
          <h2 className="profile-name">{email}</h2>
          <small className="muted">{value ? `${studyLabel(value)} · ${value.region}` : 'Анкета ещё не заполнена'}</small>
        </div>
      </section>
      <div className="grid2 profile-grid">
        <section className="card">
          <h2 className="settings-head">Маршрут</h2>
          <ul className="settings">
            <SettingRow title="Анкета" value={value ? studyLabel(value) : 'Не заполнена'} to="/start" />
            <SettingRow title="Цель" value={goal.data?.title ?? 'Не выбрана'} to="/goal" />
            <SettingRow title="Регион" value={value ? `${value.region} · ${relocationShort(value.ready_to_relocate)}` : 'Не задано'} to="/conditions" />
            <SettingRow title="Время в неделю" value={value ? (hoursRangeLabel(value.hours_per_week) ?? formatHours(value.hours_per_week)) : 'Не задано'} to="/conditions" />
            <SettingRow title="Финансы" value={value ? moneyShort(value.paid_prep, value.paid_tuition, value.track === 'school') : 'Не задано'} to="/conditions" />
            <SettingRow title="Достижения" value={achieved ? String(achieved) : 'Пока нет'} to="/achievements" />
          </ul>
          <Link to="/goal" className="textbtn settings-action">
            Начать новый маршрут
          </Link>
        </section>
        <section className="card">
          <h2 className="settings-head">Уведомления</h2>
          <ul className="settings">
            <TelegramRow />
            {me.data && <CalendarRow userId={me.data.id} />}
          </ul>
          <NotificationSettings />
        </section>
      </div>
      <div className="profile-exit">
        <Button variant="ghost" loading={logout.isPending} onClick={() => logout.mutate(undefined, { onSuccess: () => navigate('/login') })}>
          Выйти из аккаунта
        </Button>
      </div>
    </>
  )
}
