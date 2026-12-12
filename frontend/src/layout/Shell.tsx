import { Award, Bell, ChevronRight, GraduationCap, House, LayoutGrid, type LucideIcon, Menu, MessageCircle, Route as RouteIcon, UserRound } from 'lucide-react'
import { type ReactNode, useState } from 'react'
import { Link, NavLink, Navigate, Outlet, useLocation } from 'react-router-dom'

import { useGoal, useMe, useProfile, useReplanProposal } from '../api/hooks'
import { backend } from '../api/index'
import { studyLabel } from '../domain/onboarding'
import { CalendarButton } from '../features/calendar/CalendarButton'
import { ChatPanel } from '../features/chat/ChatPanel'
import { Button, EmptyState, LoadError, SampleDataNotice, Sheet, Spinner } from '../ui'

export function Brand() {
  return (
    <Link to="/" className="brand" aria-label="Т-Будущее, на главную">
      <span className="brand-mark" aria-hidden>
        Т
      </span>
      Будущее
    </Link>
  )
}

interface Section {
  to: string
  label: string
  icon: LucideIcon
  /** Shown in the bottom bar on phones; the rest are in the menu. */
  mobile: boolean
  /** A shorter name for the bottom bar, where five names share a phone's width. */
  short?: string
}

/** The sections of the prototype, in its order. */
const sections: Section[] = [
  { to: '/home', label: 'Главная', icon: House, mobile: true },
  { to: '/route', label: 'Мой маршрут', icon: RouteIcon, mobile: true, short: 'Маршрут' },
  { to: '/feed', label: 'Возможности', icon: LayoutGrid, mobile: true },
  { to: '/admission', label: 'Поступление', icon: GraduationCap, mobile: true },
  { to: '/achievements', label: 'Достижения', icon: Award, mobile: false },
  { to: '/profile', label: 'Профиль', icon: UserRound, mobile: true },
]

/** Screens reached from other screens: the top bar still says where the person is. */
const titles: Record<string, string> = {
  '/goal': 'Цель',
  '/strategies': 'Стратегии',
  '/replan': 'Изменения',
  '/staff': 'Каталог: проверка',
}

function SideNav({ onGo }: { onGo?: () => void }) {
  const goal = useGoal()
  // The number next to "Поступление" is the number of programs in the goal, as the prototype counts its portfolio.
  const programs = goal.data?.type === 'university' ? goal.data.variants.length : 0
  return (
    <nav className="nav" aria-label="Разделы">
      {sections.map(({ to, label, icon: Icon }) => (
        <NavLink key={to} to={to} className="nav-item" onClick={onGo}>
          <Icon size={20} aria-hidden />
          <span>{label}</span>
          {to === '/admission' && programs > 0 && (
            <span className="nav-num" aria-label={`программ: ${programs}`}>
              {programs}
            </span>
          )}
        </NavLink>
      ))}
    </nav>
  )
}

function SideBottom({ email, onGo }: { email: string; onGo?: () => void }) {
  const profile = useProfile()
  return (
    <div className="side-bottom">
      <div className="side-note">
        <strong>Твои цели — твой выбор</strong>
        <br />
        Маршрут меняется вместе с тобой. Прогресс сохраняется.
      </div>
      <Link to="/profile" className="profile-btn" onClick={onGo}>
        <span className="avatar" aria-hidden>
          {email.slice(0, 1).toUpperCase()}
        </span>
        <span className="grow">
          <b className="profile-btn-name">{email}</b>
          <small>{profile.data ? studyLabel(profile.data) : 'Профиль'}</small>
        </span>
        <ChevronRight size={16} aria-hidden />
      </Link>
    </div>
  )
}

/**
 * Pages for a signed-in person, laid out as the prototype: a side menu with seven sections, a note and the profile;
 * a top bar with the section, the assistant, the calendar subscription and the bell. On phones a bottom bar with five sections and a menu.
 */
export function Shell() {
  const me = useMe()
  const location = useLocation()
  const proposal = useReplanProposal(Boolean(me.data))
  const [menuOpen, setMenuOpen] = useState(false)
  const [chatOpen, setChatOpen] = useState(false)
  if (me.isPending) return <Spinner />
  if (me.isError) {
    return (
      <main className="content content-narrow">
        <LoadError error={me.error} onRetry={() => void me.refetch()} />
      </main>
    )
  }
  if (!me.data) return <Navigate to="/login" replace state={{ from: location.pathname }} />
  const section = sections.find((item) => item.to === location.pathname)?.label ?? titles[location.pathname] ?? ''
  const close = () => setMenuOpen(false)
  return (
    <div className="shell">
      <aside className="sidebar">
        <Brand />
        <div className="nav-label">Навигатор</div>
        <SideNav />
        <SideBottom email={me.data.email} />
      </aside>
      <div className="main">
        <header className="topbar">
          <div className="row">
            <button type="button" className="icon-btn mobile-menu" aria-label="Меню" onClick={() => setMenuOpen(true)}>
              <Menu size={20} aria-hidden />
            </button>
            <div className="crumb">
              <span>Т-Будущее</span>
              <ChevronRight size={14} aria-hidden />
              <b>{section}</b>
            </div>
          </div>
          <div className="top-actions">
            {backend.mocked.domain && <span className="demo">Демо · примеры данных</span>}
            <Button variant="outline" onClick={() => setChatOpen(true)}>
              <MessageCircle size={20} aria-hidden />
              <span className="top-label">Помощник</span>
            </Button>
            <CalendarButton key={me.data.id} userId={me.data.id} />
            <Link to="/replan" className="icon-btn" aria-label={proposal.data ? 'Изменения: есть новая версия маршрута' : 'Изменения'}>
              <Bell size={20} aria-hidden />
              {proposal.data && <i className="dot" aria-hidden />}
            </Link>
          </div>
        </header>
        <main className="content">
          <Outlet />
        </main>
      </div>
      <nav className="navmobile" aria-label="Разделы">
        {sections
          .filter((item) => item.mobile)
          .map(({ to, label, short, icon: Icon }) => (
            <NavLink key={to} to={to} aria-label={label}>
              <Icon size={20} aria-hidden />
              <span className="navmobile-label">{short ?? label}</span>
            </NavLink>
          ))}
      </nav>
      <Sheet open={menuOpen} onClose={close} title="Меню" side>
        <SideNav onGo={close} />
        <SideBottom email={me.data.email} onGo={close} />
      </Sheet>
      <ChatPanel open={chatOpen} onClose={() => setChatOpen(false)} />
    </div>
  )
}

/** A page without navigation: onboarding, registration, sign-in. `wide` gives room to a two-column screen. */
export function Wizard({ children, aside, size = 'form' }: { children: ReactNode; aside?: ReactNode; size?: 'form' | 'quiz' | 'wide' }) {
  return (
    <div className={`wizard wizard-${size}`}>
      <header className="wizard-top">
        <Brand />
        {aside && <div className="wizard-aside">{aside}</div>}
      </header>
      <main className="wizard-main">{children}</main>
    </div>
  )
}

export function DomainSampleNotice() {
  return backend.mocked.domain ? <SampleDataNotice /> : null
}

export function NotFound() {
  return (
    <main className="content content-narrow">
      <EmptyState title="Такой страницы нет" action={<Link to="/" className="btn btn-primary">На главную</Link>}>
        Проверь адрес или вернись на главную.
      </EmptyState>
    </main>
  )
}
