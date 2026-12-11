import { Compass, Gauge, Navigation, Route as RouteIcon, UserRound } from 'lucide-react'
import type { ReactNode } from 'react'
import { Link, NavLink, Navigate, Outlet, useLocation } from 'react-router-dom'

import { useGoal, useMe } from '../api/hooks'
import { backend } from '../api/index'
import { EmptyState, LoadError, SampleDataNotice, Spinner } from '../ui'

export function Brand() {
  return (
    <Link to="/" className="brand">
      <span className="brand-mark" aria-hidden>
        <Navigation size={18} />
      </span>
      Т-Навигатор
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

function NavLinks() {
  const goal = useGoal()
  const shown = goal.data?.type === 'university' ? [links[0]!, admissionLink, ...links.slice(1)] : links
  return (
    <>
      {shown.map(({ to, label, icon: Icon }) => (
        <NavLink key={to} to={to} className="nav-link">
          <Icon size={20} aria-hidden />
          {label}
        </NavLink>
      ))}
    </>
  )
}

/** Pages for a signed-in person: header, navigation (bottom bar on phones) and the page itself. */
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
  return (
    <>
      <header className="shell-header">
        <div className="shell-header-inner">
          <Brand />
          <nav className="nav-links" aria-label="Разделы">
            <NavLinks />
          </nav>
        </div>
      </header>
      <main className="shell-main">
        <Outlet />
      </main>
      <nav className="tabbar" aria-label="Разделы">
        <NavLinks />
      </nav>
    </>
  )
}

/** Narrow centred page without navigation: onboarding, registration, sign-in. */
export function Wizard({ children, aside }: { children: ReactNode; aside?: ReactNode }) {
  return (
    <main className="wizard">
      <div className="wizard-top">
        <Brand />
        {aside}
      </div>
      {children}
    </main>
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
