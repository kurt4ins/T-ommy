import { Compass, Gauge, Route as RouteIcon, UserRound } from 'lucide-react'
import type { ReactNode } from 'react'
import { Link, NavLink, Navigate, Outlet, useLocation } from 'react-router-dom'

import { useGoal, useMe } from '../api/hooks'
import { backend } from '../api/index'
import { EmptyState, LoadError, SampleDataNotice, Spinner } from '../ui'

export function Brand() {
  return (
    <Link to="/" className="brand" aria-label="Т-Навигатор">
      <span className="brand-mark" aria-hidden>
        Т
      </span>
      Навигатор
    </Link>
  )
}

const links = [
  { to: '/route', label: 'Маршрут', icon: RouteIcon },
  { to: '/feed', label: 'Возможности', icon: Compass },
  { to: '/profile', label: 'Профиль', icon: UserRound },
]

/** Scores against passing scores make sense only for a university goal. */
const admissionLink = { to: '/admission', label: 'Баллы', icon: Gauge }

/** Screens reached from other screens: the top bar still says where the person is. */
const titles: Record<string, string> = {
  '/goal': 'Цель',
  '/strategies': 'Стратегии',
  '/replan': 'Новый план',
  '/achievements': 'Достижения',
  '/staff': 'Каталог: проверка',
}

function useSections() {
  const goal = useGoal()
  return goal.data?.type === 'university' ? [links[0]!, admissionLink, ...links.slice(1)] : links
}

function NavLinks() {
  return (
    <>
      {useSections().map(({ to, label, icon: Icon }) => (
        <NavLink key={to} to={to} className="nav-link">
          <Icon size={20} aria-hidden />
          {label}
        </NavLink>
      ))}
    </>
  )
}

/**
 * Pages for a signed-in person: a side menu and a top bar with the name of the section;
 * on phones the menu becomes a bottom bar.
 */
export function Shell() {
  const me = useMe()
  const location = useLocation()
  if (me.isPending) return <Spinner />
  if (me.isError) {
    return (
      <main className="shell-main shell-main-narrow">
        <LoadError error={me.error} onRetry={() => void me.refetch()} />
      </main>
    )
  }
  if (!me.data) return <Navigate to="/login" replace state={{ from: location.pathname }} />
  const section = [...links, admissionLink].find((link) => link.to === location.pathname)?.label ?? titles[location.pathname]
  return (
    <div className="shell">
      <aside className="shell-side">
        <Brand />
        <nav className="side-nav" aria-label="Разделы">
          <span className="side-nav-label" aria-hidden>
            Разделы
          </span>
          <NavLinks />
        </nav>
        <Link to="/profile" className="side-profile">
          <span className="avatar" aria-hidden>
            {me.data.email.slice(0, 1).toUpperCase()}
          </span>
          <span className="side-profile-text">
            <span className="side-profile-name">{me.data.email}</span>
            <span className="caption">Профиль и настройки</span>
          </span>
        </Link>
      </aside>
      <div className="shell-body">
        <header className="shell-top">
          <span className="shell-top-brand">
            <Brand />
          </span>
          {section && <span className="shell-crumb">{section}</span>}
        </header>
        <main className="shell-main">
          <Outlet />
        </main>
      </div>
      <nav className="tabbar" aria-label="Разделы">
        <NavLinks />
      </nav>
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
    <main className="shell-main shell-main-narrow">
      <EmptyState title="Такой страницы нет" action={<Link to="/" className="btn btn-primary">На главную</Link>}>
        Проверь адрес или вернись на главную.
      </EmptyState>
    </main>
  )
}
