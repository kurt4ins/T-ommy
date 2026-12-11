import { List, MessageCircle, Waypoints } from 'lucide-react'
import { Suspense, lazy, useMemo, useState } from 'react'
import { Link, Navigate } from 'react-router-dom'

import { useAcceptedVersion, useGoal, useReplanProposal } from '../api/hooks'
import { plural } from '../domain/format'
import { buildRouteModel, progressOf } from '../domain/graph'
import { strategyLabels } from '../domain/labels'
import { ChatPanel } from '../features/chat/ChatPanel'
import { StepCard } from '../features/route/StepCard'
import { StepList } from '../features/route/StepList'
import { DomainSampleNotice } from '../layout/Shell'
import { pendingFacts } from '../domain/caveats'
import { PlanCaveats } from '../features/route/PlanCaveats'
import { Alert, Button, Card, LoadError, PageHeader, Segmented, Spinner } from '../ui'

// The graph library is heavy and a phone may never open the graph: load it on demand.
const RouteGraph = lazy(() => import('../features/route/RouteGraph').then((module) => ({ default: module.RouteGraph })))

type View = 'list' | 'graph'

/** A phone starts with the list; the graph is one tap away. */
function defaultView(): View {
  return typeof window.matchMedia === 'function' && window.matchMedia('(min-width: 768px)').matches ? 'graph' : 'list'
}

export function RouteScreen() {
  const goal = useGoal()
  const accepted = useAcceptedVersion()
  const proposal = useReplanProposal()
  const [view, setView] = useState<View>(defaultView)
  const [layoutFailed, setLayoutFailed] = useState(false)
  const [selected, setSelected] = useState<string | null>(null)
  const [chatOpen, setChatOpen] = useState(false)

  const variants = goal.data?.variants
  const version = accepted.data
  const model = useMemo(() => (version && variants ? buildRouteModel(version, variants) : null), [version, variants])

  if (goal.isPending || accepted.isPending) return <Spinner />
  if (goal.isError) return <LoadError error={goal.error} onRetry={() => void goal.refetch()} />
  if (accepted.isError) return <LoadError error={accepted.error} onRetry={() => void accepted.refetch()} />
  if (!goal.data) return <Navigate to="/" replace />
  if (!version || !model) return <Navigate to="/strategies" replace />

  const progress = progressOf(version.steps)
  const facts = pendingFacts(version.metrics)
  const failedSteps = version.steps.filter((step) => step.status === 'failed').length
  const selectedNode = model.nodes.find((node) => node.id === selected) ?? null
  return (
    <div className="stack-lg">
      <PageHeader
        title="Маршрут"
        lead={`${goal.data.title} · ${strategyLabels[version.strategy]} · версия ${version.number}`}
        action={
          <Button onClick={() => setChatOpen(true)}>
            <MessageCircle size={18} aria-hidden />
            Спросить
          </Button>
        }
      />
      <DomainSampleNotice />
      {proposal.data && (
        <Alert tone="warning" title="Есть новая версия маршрута" action={<Link to="/replan" className="btn btn-sm btn-primary">Посмотреть</Link>}>
          Текущий маршрут действует, пока ты не примешь новый.
        </Alert>
      )}
      {!proposal.data && (
        <p className="caption">
          Что менялось в маршруте и почему, смотри в разделе <Link to="/replan">«Изменения»</Link>.
        </p>
      )}
      <PlanCaveats metrics={version.metrics} />
      {goal.data.type === 'university' && (
        <p className="caption">
          Как твои баллы соотносятся с проходными прошлого года, смотри в разделе <Link to="/admission">«Баллы»</Link>.
        </p>
      )}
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
      <Card className="stack-sm">
        <div className="row-between">
          <strong>
            Сделано {progress.done} из {progress.total} {plural(progress.total, 'шага', 'шагов', 'шагов')}
            {failedSteps > 0 && ` · не получилось: ${failedSteps}`}
          </strong>
          <span className="legend">
            <span className="legend-swatch" aria-hidden />
            Общий шаг: работает на несколько вариантов
          </span>
        </div>
        <div className="progress" role="progressbar" aria-label="Сделано шагов" aria-valuemin={0} aria-valuemax={progress.total} aria-valuenow={progress.done}>
          <span style={{ width: `${progress.total ? (progress.done / progress.total) * 100 : 0}%` }} />
        </div>
      </Card>
      <div className="route-toolbar">
        <Segmented
          label="Вид маршрута"
          value={view}
          onChange={(next) => {
            setLayoutFailed(false)
            setView(next)
          }}
          options={[
            { value: 'list', label: 'Список', icon: <List size={16} aria-hidden /> },
            { value: 'graph', label: 'Граф', icon: <Waypoints size={16} aria-hidden /> },
          ]}
        />
        {view === 'graph' && <span className="caption">Карточки можно двигать. План от этого не меняется</span>}
      </div>
      {layoutFailed && <Alert tone="warning">Не удалось разложить граф. Показываем те же шаги списком.</Alert>}
      {view === 'graph' && !layoutFailed ? (
        <Suspense fallback={<Spinner label="Раскладываем граф" />}>
          <RouteGraph
            model={model}
            onSelect={setSelected}
            onLayoutError={() => {
              setLayoutFailed(true)
              setView('list')
            }}
          />
        </Suspense>
      ) : (
        <StepList model={model} onSelect={setSelected} />
      )}
      <StepCard node={selectedNode} onClose={() => setSelected(null)} />
      <ChatPanel open={chatOpen} onClose={() => setChatOpen(false)} />
    </div>
  )
}
