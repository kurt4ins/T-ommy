import { ArrowRight, ChevronRight, Clock, GraduationCap, Pencil, Route as RouteIcon, SlidersHorizontal, Target } from 'lucide-react'
import { Suspense, lazy, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'

import { useAdmission, useFeed, useProfile } from '../api/hooks'
import { availableSteps, isBlocked } from '../domain/availability'
import { plural } from '../domain/format'
import { progressOf } from '../domain/graph'
import { strategyLabels } from '../domain/labels'
import { stagesGraph } from '../domain/levels'
import { studyLabel } from '../domain/onboarding'
import { OpportunityCard } from '../features/feed/OpportunityCard'
import { StepCard } from '../features/route/StepCard'
import { TaskRow } from '../features/route/TaskRow'
import { usePlan } from '../features/route/usePlan'
import { DomainSampleNotice } from '../layout/Shell'
import { LoadError, PageHeader, Spinner } from '../ui'

// The graph library is heavy: the home page loads it only when there is a route to draw.
const RouteGraph = lazy(() => import('../features/route/RouteGraph').then((module) => ({ default: module.RouteGraph })))

function Progress({ value }: { value: number }) {
  return (
    <div className="progress" role="progressbar" aria-label="Маршрут выполнен" aria-valuemin={0} aria-valuemax={100} aria-valuenow={value}>
      <span style={{ width: `${value}%` }} />
    </div>
  )
}

function AdmissionCard() {
  const admission = useAdmission()
  return (
    <section className="card">
      <div className="row-between">
        <h2>Поступление</h2>
        <Link to="/admission" className="textbtn">
          Сравнить <ChevronRight size={18} aria-hidden />
        </Link>
      </div>
      <p className="muted section-lead">Проходные прошлого года, не прогноз</p>
      {admission.isPending && <Spinner />}
      {admission.isError && <LoadError error={admission.error} onRetry={() => void admission.refetch()} />}
      {admission.data?.slice(0, 3).map((item) => {
        const budget = item.result.comparisons.find((line) => line.funding === 'budget') ?? item.result.comparisons[0]
        const [university, ...rest] = item.label.split(' · ')
        return (
          <div key={item.variant_id} className="taskrow">
            <div className="grow">
              <b>{rest.join(' · ') || item.label}</b>
              <small>{university}</small>
            </div>
            <b>{budget?.passing_score ?? '—'}</b>
          </div>
        )
      })}
      <Link to="/admission" className="btn btn-secondary btn-block card-action">
        <SlidersHorizontal size={18} aria-hidden /> Что, если изменятся баллы?
      </Link>
    </section>
  )
}

function SharpenCard() {
  return (
    <section className="card stack">
      <h2>Сделай маршрут точнее</h2>
      <p className="muted">Добавь достижения или уточни ответы, чтобы подобрать следующие шаги.</p>
      <Link to="/start" className="btn btn-secondary">
        <Pencil size={18} aria-hidden /> Уточнить ответы
      </Link>
      <Link to="/achievements" className="btn btn-outline">
        Добавить достижение
      </Link>
    </section>
  )
}

/** The start page of the prototype: the goal in a yellow block, three numbers, what to do this week, the admission and what may fit. */
export function Home() {
  const { goal, accepted, model, pending, failed } = usePlan()
  const profile = useProfile()
  const feed = useFeed()
  const [selected, setSelected] = useState<string | null>(null)
  const [previewFailed, setPreviewFailed] = useState(false)
  const stages = useMemo(() => (model ? stagesGraph(model) : null), [model])

  if (pending || profile.isPending) return <Spinner />
  if (failed) return <LoadError error={failed.error} onRetry={() => void failed.refetch()} />

  const version = accepted.data
  const study = profile.data ? studyLabel(profile.data) : null
  const progress = version ? progressOf(version.steps) : { done: 0, total: 0 }
  const percent = progress.total ? Math.round((progress.done / progress.total) * 100) : 0
  const next = version && model ? availableSteps(version.steps, version.edges).slice(0, 3) : []
  const nodes = new Map(model?.nodes.map((node) => [node.id, node]))
  const university = goal.data?.type === 'university'
  const title = goal.data?.title ?? 'Найди свой путь в ИТ'

  return (
    <>
      <PageHeader eyebrow="Твой личный навигатор" title="Привет!" lead={[study, goal.data?.title].filter(Boolean).join(' · ') || 'Начнём с цели'} />
      <DomainSampleNotice />
      <section className="hero">
        <div>
          <div className="eyebrow hero-eyebrow">Твоё направление</div>
          <h1>{title}</h1>
          <p>
            {version
              ? `${strategyLabels[version.strategy]}. Маршрут состоит из конкретных шагов, которые можно делать в своём темпе.`
              : goal.data
                ? 'Цель выбрана. Осталось сравнить маршруты и выбрать один.'
                : 'Выбери цель, и соберём маршрут из конкретных шагов.'}
          </p>
          <div className="row">
            <Link to={version ? '/route' : goal.data ? '/strategies' : '/goal'} className="btn btn-primary">
              {version ? 'Открыть маршрут' : goal.data ? 'Сравнить маршруты' : 'Выбрать цель'} <ArrowRight size={20} aria-hidden />
            </Link>
            <Link to="/start" className="btn btn-outline">
              <Pencil size={18} aria-hidden /> Уточнить анкету
            </Link>
          </div>
        </div>
        {model && stages && stages.nodes.length > 0 && !previewFailed ? (
          <Link to="/route" className="mini-route" aria-label="Открыть «Мой маршрут»">
            <span className="mini-route-head">
              <span>Твой маршрут по этапам</span>
              <ArrowRight size={16} aria-hidden />
            </span>
            <span className="mini-route-body">
              <Suspense fallback={<Spinner label="Рисуем маршрут" />}>
                <RouteGraph model={model} summary={stages} preview onSelect={() => undefined} onLayoutError={() => setPreviewFailed(true)} />
              </Suspense>
            </span>
          </Link>
        ) : (
          <div className="mini-route mini-route-empty">{version ? 'Открой маршрут, чтобы увидеть шаги.' : 'Здесь появится твой маршрут, когда выберешь его.'}</div>
        )}
      </section>
      <div className="stats">
        <div className="stat">
          <div className="stat-icon">
            <Target size={20} aria-hidden />
          </div>
          <div>
            <b>{percent}%</b>
            <small>Маршрут выполнен</small>
          </div>
        </div>
        <div className="stat">
          <div className="stat-icon">
            <Clock size={20} aria-hidden />
          </div>
          <div>
            <b>{profile.data ? `${profile.data.hours_per_week} ч` : '—'}</b>
            <small>В неделю на подготовку</small>
          </div>
        </div>
        <div className="stat">
          <div className="stat-icon">{university ? <GraduationCap size={20} aria-hidden /> : <RouteIcon size={20} aria-hidden />}</div>
          <div>
            <b>{university ? goal.data!.variants.length : progress.total}</b>
            <small>{university ? 'Программ в цели' : 'Шагов в маршруте'}</small>
          </div>
        </div>
      </div>
      <div className="grid2 home-grid">
        <section className="card">
          <div className="row-between">
            <h2>На этой неделе</h2>
            <Link to="/route" className="textbtn">
              Весь маршрут <ChevronRight size={18} aria-hidden />
            </Link>
          </div>
          <p className="muted section-lead">Начни с доступных шагов</p>
          {next.length === 0 && <p className="muted">{version ? 'Все доступные шаги выполнены.' : 'Шаги появятся, когда выберешь маршрут.'}</p>}
          {version &&
            next.map((step) => {
              const node = nodes.get(step.id)
              return node ? <TaskRow key={step.id} node={node} blocked={isBlocked(step, version.steps, version.edges)} onOpen={setSelected} /> : null
            })}
          <div className="home-progress">
            <Progress value={percent} />
            <small>
              {progress.done} из {progress.total} {plural(progress.total, 'шага', 'шагов', 'шагов')} выполнено
            </small>
          </div>
        </section>
        {university && version ? <AdmissionCard /> : <SharpenCard />}
      </div>
      <div className="section-title">
        <h2>Может тебе подойти</h2>
        <Link to="/feed" className="textbtn">
          Все возможности <ArrowRight size={18} aria-hidden />
        </Link>
      </div>
      {feed.isPending && <Spinner />}
      {feed.isError && <LoadError error={feed.error} onRetry={() => void feed.refetch()} />}
      {feed.data && feed.data.items.length === 0 && <p className="muted">Новых возможностей пока нет. Каталог обновляется сам.</p>}
      <div className="grid3">
        {feed.data?.items.slice(0, 3).map((item) => (
          <OpportunityCard key={item.id} item={item} />
        ))}
      </div>
      {model && <StepCard node={model.nodes.find((node) => node.id === selected) ?? null} onClose={() => setSelected(null)} />}
    </>
  )
}
