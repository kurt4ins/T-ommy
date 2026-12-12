import { Check, Layers, List, Map as MapIcon, RotateCcw, Target } from 'lucide-react'
import { Suspense, lazy, useMemo, useState } from 'react'
import { Link, Navigate } from 'react-router-dom'

import { useProfile, useReplanProposal } from '../api/hooks'
import { pendingFacts } from '../domain/caveats'
import { isBlocked } from '../domain/availability'
import { formatHours } from '../domain/format'
import { orderForList, progressOf } from '../domain/graph'
import { stepKindLabel, strategyLabels } from '../domain/labels'
import { type GraphLevel, overviewGraph, stagesGraph } from '../domain/levels'
import { TrackView } from '../features/analytics/TrackView'
import { PlanCaveats } from '../features/route/PlanCaveats'
import { StepCard } from '../features/route/StepCard'
import { StepList } from '../features/route/StepList'
import { TaskRow } from '../features/route/TaskRow'
import { usePlan } from '../features/route/usePlan'
import { DomainSampleNotice } from '../layout/Shell'
import { Alert, Button, LoadError, PageHeader, Sheet, Spinner } from '../ui'

// The graph library is heavy and a phone may never open the graph: load it on demand.
const RouteGraph = lazy(() => import('../features/route/RouteGraph').then((module) => ({ default: module.RouteGraph })))

const LEVELS: { value: GraphLevel; label: string }[] = [
  { value: 'overview', label: 'Направления' },
  { value: 'stages', label: 'Этапы' },
  { value: 'tasks', label: 'Задачи' },
]

/** A phone starts with the list, as in the prototype; the map is one tap away. */
function startsWithList(): boolean {
  return !(typeof window.matchMedia === 'function' && window.matchMedia('(min-width: 768px)').matches)
}

export function RouteScreen() {
  const { goal, accepted, model, pending, failed } = usePlan()
  const profile = useProfile()
  const proposal = useReplanProposal()
  const [listMode, setListMode] = useState(startsWithList)
  const [level, setLevel] = useState<GraphLevel>('stages')
  const [layoutFailed, setLayoutFailed] = useState(false)
  const [layoutKey, setLayoutKey] = useState(0)
  const [selected, setSelected] = useState<string | null>(null)

  const variants = goal.data?.variants
  const goalTitle = goal.data?.title ?? ''
  const summary = useMemo(() => {
    if (!model || !variants || level === 'tasks') return null
    return level === 'stages' ? stagesGraph(model) : overviewGraph(model, goalTitle, variants)
  }, [model, variants, level, goalTitle])

  if (pending) return <Spinner />
  if (failed) return <LoadError error={failed.error} onRetry={() => void failed.refetch()} />
  if (!goal.data) return <Navigate to="/" replace />
  const version = accepted.data
  if (!version || !model) return <Navigate to="/strategies" replace />

  const progress = progressOf(version.steps)
  const percent = progress.total ? Math.round((progress.done / progress.total) * 100) : 0
  const hoursLeft = version.steps.filter((step) => step.status === 'planned' || step.status === 'in_progress').reduce((sum, step) => sum + step.hours_planned, 0)
  const facts = pendingFacts(version.metrics)
  const stepNode = model.nodes.find((node) => node.id === selected) ?? null
  const group = summary?.nodes.find((node) => node.id === selected) ?? null
  const showList = listMode || layoutFailed

  return (
    <>
      <PageHeader
        title="Мой маршрут"
        lead="Один план подготовки для нескольких целей. Двигай карточки и меняй масштаб."
        action={
          <div className="row">
            <Link to="/replan" className="btn btn-outline">
              <Layers size={18} aria-hidden /> Изменения
            </Link>
            <Link to="/conditions" className="btn btn-primary">
              <RotateCcw size={18} aria-hidden /> Обновить маршрут
            </Link>
          </div>
        }
      />
      <DomainSampleNotice />
      <TrackView event="route_viewed" properties={{ screen: 'route', strategy: version.strategy, progress_percent: percent }} />
      <div className="stack route-alerts">
        {proposal.data && (
          <Alert tone="warning" title="Есть новая версия маршрута" action={<Link to="/replan" className="btn btn-sm btn-primary">Посмотреть</Link>}>
            Текущий маршрут действует, пока ты не примешь новый.
          </Alert>
        )}
        <PlanCaveats metrics={version.metrics} />
        {(version.feasibility === 'conditional' || facts.length > 0) && (
          <Alert tone="info" title="Маршрут условный: часть фактов ждёт подтверждения">
            {facts.length > 0 && (
              <ul className="plain-list">
                {facts.map((fact) => (
                  <li key={fact}>{fact}</li>
                ))}
              </ul>
            )}
          </Alert>
        )}
        {version.steps.length === 0 && (
          <Alert tone="warning" title="В маршруте не осталось шагов" action={<Link to="/goal" className="btn btn-sm">Изменить цель</Link>}>
            После последних изменений в каталоге нет открытых шагов к этой цели. Можно выбрать другую цель или спросить помощника, что делать дальше.
          </Alert>
        )}
      </div>
      <section className="card route-summary">
        <div className="row">
          <span className="stat-icon">
            <Target size={20} aria-hidden />
          </span>
          <div>
            <h3>{goal.data.title}</h3>
            <small className="muted">
              Версия {version.number} · {strategyLabels[version.strategy]}
              {profile.data && ` · ${profile.data.hours_per_week} ч в неделю`} · {formatHours(hoursLeft)} осталось
            </small>
          </div>
        </div>
        <div className="route-progress">
          <div className="row-between">
            <small className="muted">Прогресс</small>
            <b>{percent}%</b>
          </div>
          <div className="progress" role="progressbar" aria-label="Сделано шагов" aria-valuemin={0} aria-valuemax={progress.total} aria-valuenow={progress.done}>
            <span style={{ width: `${percent}%` }} />
          </div>
        </div>
      </section>
      <section className="card graphcard">
        <div className="graphbar">
          <div className="tabs" role="group" aria-label="Уровень карты">
            {LEVELS.map((item) => (
              <button
                key={item.value}
                type="button"
                className={level === item.value ? 'on' : undefined}
                aria-pressed={level === item.value}
                onClick={() => {
                  setLevel(item.value)
                  setSelected(null)
                }}
              >
                {item.label}
              </button>
            ))}
          </div>
          <div className="row">
            <Button
              variant="outline"
              onClick={() => {
                setLayoutFailed(false)
                setListMode(!showList)
              }}
            >
              {showList ? <MapIcon size={18} aria-hidden /> : <List size={18} aria-hidden />}
              {showList ? 'Карта' : 'Список'}
            </Button>
            <Button variant="outline" disabled={showList} onClick={() => setLayoutKey(layoutKey + 1)}>
              <RotateCcw size={18} aria-hidden /> Сбросить
            </Button>
          </div>
        </div>
        {layoutFailed && (
          <div className="graph-alert">
            <Alert tone="warning">Не удалось разложить граф. Показываем те же шаги списком.</Alert>
          </div>
        )}
        {showList ? (
          <div className="graph-list">
            {level === 'tasks' ? (
              <StepList model={model} onSelect={setSelected} />
            ) : (
              [...new Set(orderForList(model).map((node) => node.step.kind))].map((kind) => (
                <div key={kind} className="graph-list-group">
                  <h3>{stepKindLabel(kind)}</h3>
                  {orderForList(model)
                    .filter((node) => node.step.kind === kind)
                    .map((node) => (
                      <TaskRow key={node.id} node={node} blocked={isBlocked(node.step, version.steps, version.edges)} onOpen={setSelected} />
                    ))}
                </div>
              ))
            )}
          </div>
        ) : (
          <div className="graphbody" aria-label="Интерактивная карта маршрута">
            <Suspense fallback={<Spinner label="Раскладываем граф" />}>
              <RouteGraph key={`${level}-${layoutKey}`} model={model} summary={summary} onSelect={setSelected} onLayoutError={() => setLayoutFailed(true)} />
            </Suspense>
          </div>
        )}
        {!showList && (
          <div className="graphlegend">
            <span className="row">
              <i className="legendline" aria-hidden /> Обязательная зависимость
            </span>
            <span className="row">
              <i className="legendline dotline" aria-hidden /> Принадлежность к цели
            </span>
            <span className="row">
              <span className="legend-swatch" aria-hidden /> Общий шаг для нескольких вариантов
            </span>
            <span className="row legend-done">
              <Check size={15} aria-hidden /> Выполнено
            </span>
            <span className="legend-hint">Колесо — масштаб · перетаскивание — расположение</span>
          </div>
        )}
      </section>
      {!showList && <p className="footer-note">Перемещение карточек меняет только вид карты, а не порядок выполнения. Общая подготовка учитывается один раз.</p>}
      <StepCard node={stepNode} onClose={() => setSelected(null)} />
      <Sheet open={group !== null} onClose={() => setSelected(null)} title={group?.title ?? ''} side>
        {group && (
          <div>
            <p className="muted">
              {group.head} · выполнено {group.done} из {group.total}
            </p>
            {group.stepIds.map((id) => {
              const node = model.nodes.find((item) => item.id === id)
              return node ? <TaskRow key={id} node={node} blocked={isBlocked(node.step, version.steps, version.edges)} onOpen={setSelected} /> : null
            })}
          </div>
        )}
      </Sheet>
    </>
  )
}
