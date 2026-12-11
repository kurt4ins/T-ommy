import { Award, BellRing, CalendarDays, Check, ChevronRight, Clock, ListChecks, LogOut, Moon, Pencil, Route as RouteIcon, Send, Target, Wallet } from 'lucide-react'
import { type ReactNode, useState } from 'react'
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
const DEFAULT_QUIET_HOURS: QuietHours = { from: '22:00', to: '08:00' }
const TIME = /^([01]\d|2[0-3]):[0-5]\d$/

/** One line of a settings list: an icon, what it is, its current value and where to change it. */
function SettingRow({ icon, title, value, to, action, children }: { icon: ReactNode; title: string; value: ReactNode; to?: string; action?: ReactNode; children?: ReactNode }) {
  const body = (
    <>
      <span className="setting-icon" aria-hidden>
        {icon}
      </span>
      <span className="grow setting-text">
        <b>{title}</b>
        <small>{value}</small>
      </span>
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
  const action = linked ? (
    <Button size="sm" variant="ghost" loading={unlink.isPending} onClick={() => unlink.mutate()}>
      Отключить
    </Button>
  ) : code || bot.isPending || !configured ? null : (
    <Button size="sm" variant="primary" loading={createCode.isPending} onClick={() => createCode.mutate()}>
      Подключить
    </Button>
  )
  const value = linked ? (
    <span className="setting-on">
      <Check size={14} aria-hidden /> Подключён
    </span>
  ) : (
    'Бот напомнит о дедлайнах и пришлёт сводку за неделю'
  )
  const more =
    !linked && code ? (
      <div className="stack-sm">
        <p>
          {link ? (
            <>
              Открой <a href={link} target="_blank" rel="noreferrer">бота{username ? ` @${username}` : ''}</a> и нажми «Запустить». Или отправь ему команду:
            </>
          ) : (
            'Отправь боту команду:'
          )}
        </p>
        <span className="code">/start {code}</span>
        <div className="row">
          {link && (
            <a className="btn btn-primary btn-sm" href={link} target="_blank" rel="noreferrer">
              <Send size={16} aria-hidden /> Открыть бота
            </a>
          )}
          <Button size="sm" variant="outline" loading={me.isFetching} onClick={() => void me.refetch()}>
            Я нажал «Запустить»
          </Button>
        </div>
        <p className="caption">Код одноразовый и действует недолго.</p>
      </div>
    ) : bot.isError ? (
      <LoadError error={bot.error} onRetry={() => void bot.refetch()} />
    ) : !linked && bot.data && !configured ? (
      <p className="caption">Бот на этом сервере пока не настроен, поэтому подключить Telegram нельзя. Дедлайны можно получать через календарь.</p>
    ) : (createCode.isError || unlink.isError) ? (
      <Alert tone="error">{errorText(createCode.error ?? unlink.error)}</Alert>
    ) : null
  return (
    <SettingRow icon={<Send size={20} />} title="Telegram" value={value} action={action}>
      {backend.mocked.accounts && (more || !linked) ? <SampleDataNotice /> : null}
      {more}
    </SettingRow>
  )
}

function CalendarRow({ userId }: { userId: string }) {
  const [state, mark] = useCalendarMark(userId)
  const [open, setOpen] = useState(false)
  return (
    <SettingRow
      icon={<CalendarDays size={20} />}
      title="Календарь"
      value={
        state === 'connected' ? (
          <span className="setting-on">
            <Check size={14} aria-hidden /> Подключён
          </span>
        ) : (
          'Дедлайны маршрута в твоём календаре'
        )
      }
      action={
        <Button
          size="sm"
          variant={state === 'connected' ? 'ghost' : 'outline'}
          aria-expanded={open}
          onClick={() => {
            if (state === 'new') mark('seen')
            setOpen(!open)
          }}
        >
          {open ? 'Свернуть' : state === 'connected' ? 'Настроить' : 'Подключить'}
        </Button>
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
      <h3 className="settings-title">Что присылать</h3>
      <ul className="settings">
        <SettingRow
          icon={<BellRing size={20} />}
          title="Дедлайны"
          value="Напомним за 7 дней и за день"
          action={<Switch label="Напоминания о дедлайнах" checked={value.deadline_reminders} disabled={save.isPending} onChange={(on) => save.mutate({ ...value, deadline_reminders: on })} />}
        />
        <SettingRow
          icon={<ListChecks size={20} />}
          title="Сводка за неделю"
          value="Шаги на неделю и ближайшие дедлайны"
          action={<Switch label="Сводка за неделю" checked={value.weekly_digest} disabled={save.isPending} onChange={(on) => save.mutate({ ...value, weekly_digest: on })} />}
        />
        <SettingRow
          icon={<Moon size={20} />}
          title="Тихие часы"
          value={quiet ? 'Ночью бот молчит, а накопившееся пришлёт утром' : 'Бот пишет в любое время'}
          action={<Switch label="Тихие часы" checked={quiet !== null} disabled={save.isPending} onChange={(on) => save.mutate({ ...value, quiet_hours: on ? DEFAULT_QUIET_HOURS : null })} />}
        >
          {quiet && <QuietHoursFields value={quiet} disabled={save.isPending} onSave={(quiet_hours) => save.mutate({ ...value, quiet_hours })} />}
        </SettingRow>
      </ul>
      {save.isError && <Alert tone="error">{errorText(save.error)}</Alert>}
    </>
  )
}

function moneyText(paidPrep: boolean, paidTuition: boolean, school: boolean): string {
  const prep = paidPrep ? 'Готов платить за курсы' : 'Только бесплатные возможности'
  return school ? `${prep}, ${paidTuition ? 'платное обучение рассматриваю' : 'вуз только на бюджет'}` : prep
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
        <Link to="/start" className="btn btn-outline">
          <Pencil size={18} aria-hidden /> {value ? 'Изменить анкету' : 'Заполнить анкету'}
        </Link>
      </section>
      <div className="grid2 profile-grid">
        <section className="card">
          <h2>Мой маршрут</h2>
          <ul className="settings">
            <SettingRow icon={<Target size={20} />} title="Цель" value={goal.data?.title ?? 'Пока не выбрана'} to="/goal" />
            <SettingRow
              icon={<Clock size={20} />}
              title="Время на подготовку"
              value={value ? `${hoursRangeLabel(value.hours_per_week) ?? formatHours(value.hours_per_week)} в неделю` : 'Пока не задано'}
              to="/conditions"
            />
            <SettingRow icon={<Wallet size={20} />} title="Деньги" value={value ? moneyText(value.paid_prep, value.paid_tuition, value.track === 'school') : 'Пока не задано'} to="/conditions" />
            <SettingRow icon={<Award size={20} />} title="Достижения" value={achieved ? `Записано: ${achieved}` : 'Пока пусто'} to="/achievements" />
            <SettingRow icon={<RouteIcon size={20} />} title="Начать новый маршрут" value="Другая цель, прогресс сохранится" to="/goal" />
          </ul>
        </section>
        <section className="card">
          <h2>Напоминания</h2>
          <ul className="settings">
            <TelegramRow />
            {me.data && <CalendarRow userId={me.data.id} />}
          </ul>
          <NotificationSettings />
        </section>
      </div>
      <div className="profile-exit">
        <Button variant="ghost" loading={logout.isPending} onClick={() => logout.mutate(undefined, { onSuccess: () => navigate('/login') })}>
          <LogOut size={18} aria-hidden /> Выйти из аккаунта
        </Button>
      </div>
    </>
  )
}
