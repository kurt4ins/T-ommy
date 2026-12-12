import { Link, Navigate, useNavigate } from 'react-router-dom'

import { useAcceptedVersion, useBuildRun, useBuildStartError, useGoal, usePlanActions, useProfile, useProposeStrategies, useSkippedStrategies, useStartBuild, useStrategies } from '../api/hooks'
import type { SkippedStrategy } from '../api/types'
import { isActive, isAgentNotNow, isGoalUnreachable, isRefused, refusalText } from '../domain/agent'
import { compareStrategies } from '../domain/comparison'
import { todayIso } from '../domain/format'
import { strategyLabels } from '../domain/labels'
import { TrackView } from '../features/analytics/TrackView'
import { AgentStages } from '../features/route/AgentStages'
import { StrategyComparison } from '../features/route/StrategyComparison'
import { DomainSampleNotice } from '../layout/Shell'
import { Alert, Button, Card, EmptyState, LoadError, PageHeader, Spinner } from '../ui'
import { errorText } from '../ui/errors'

/**
 * Why a strategy gave no route. A strategy that turned out the same as another one is not a failure
 * and is not mentioned.
 */
function skippedText(item: SkippedStrategy): string | null {
  const name = strategyLabels[item.strategy]
  if (item.reason === 'duplicate') return null
  // The server's own words first: it knows, for example, that the olympiads' deadlines have passed.
  if (item.message?.trim()) return `${name}: ${item.message.trim().replace(/\.$/, '')}`
  if (item.reason === 'empty') return `${name}: в каталоге сейчас нет подходящих шагов`
  return `${name}: ${item.messages.length > 0 ? item.messages.join('. ') : 'маршрут не прошёл проверку'}`
}

function Skipped({ items }: { items: SkippedStrategy[] }) {
  const lines = items.map(skippedText).filter((line): line is string => line !== null)
  if (lines.length === 0) return null
  return (
    <ul className="plain-list stack-sm">
      {lines.map((line) => (
        <li key={line}>{line}</li>
      ))}
    </ul>
  )
}

/** The proposed routes to the same goal, compared before the person picks one. */
export function Strategies() {
  const navigate = useNavigate()
  const goal = useGoal()
  const profile = useProfile()
  const run = useBuildRun()
  const building = isActive(run.data)
  const last = run.data ?? null
  const strategies = useStrategies(run.isSuccess && !building)
  const accepted = useAcceptedVersion()
  const skipped = useSkippedStrategies()
  const startError = useBuildStartError()
  const start = useStartBuild()
  const propose = useProposeStrategies()
  const { accept } = usePlanActions()

  if (goal.isPending || run.isPending || accepted.isPending) return <Spinner />
  if (goal.isError) return <LoadError error={goal.error} onRetry={() => void goal.refetch()} />
  if (run.isError) return <LoadError error={run.error} onRetry={() => void run.refetch()} />
  if (!goal.data) return <Navigate to="/goal" replace />

  if (isActive(run.data)) {
    return (
      <div className="stack-lg">
        <PageHeader title="Строим маршруты" lead="Обычно это занимает меньше минуты. Страницу можно закрыть: результат сохранится." />
        <DomainSampleNotice />
        <Card>
          <AgentStages run={run.data} />
        </Card>
      </div>
    )
  }
  if (strategies.isPending || propose.isPending || start.isPending) return <Spinner label="Строим маршруты" />
  if (strategies.isError) return <LoadError error={strategies.error} onRetry={() => void strategies.refetch()} />

  if (strategies.data.length === 0) {
    const asked = propose.isError || Boolean(startError.data)
    if (accepted.data && !asked && !isRefused(last)) return <Navigate to="/route" replace />
    // The agent's "no" is not a breakage: the reason in its own words, and what can be done next.
    const refusal = isRefused(last) ? refusalText(last) : null
    // Asking again changes nothing until the profile or the goal does: the screen leads there instead.
    if (isGoalUnreachable(startError.data) || last?.error === 'goal_unreachable') {
      return (
        <EmptyState
          title="К этой цели маршрут не построить"
          action={
            <div className="row">
              <Link to="/profile" className="btn btn-primary">
                Изменить профиль
              </Link>
              <Link to="/goal" className="btn">
                Выбрать другую цель
              </Link>
            </div>
          }
        >
          {startError.data ? errorText(startError.data) : refusal}
        </EmptyState>
      )
    }
    return (
      <div className="stack">
        {propose.isError && <Alert tone="error">{errorText(propose.error)}</Alert>}
        {Boolean(startError.data) && <Alert tone={isAgentNotNow(startError.data) ? 'info' : 'error'}>{errorText(startError.data)}</Alert>}
        <EmptyState
          title={refusal ? 'Маршрут пока не готов' : 'Маршрутов пока нет'}
          action={
            <div className="row">
              <Button variant="primary" onClick={() => start.mutate()}>
                {refusal ? 'Попросить ещё раз' : 'Построить маршруты'}
              </Button>
              <Button onClick={() => propose.mutate()}>Собрать по каталогу без помощника</Button>
              <Link to="/goal" className="btn">
                Изменить цель
              </Link>
            </div>
          }
        >
          {refusal ?? 'Цель сохранена.'} Можно попросить помощника ещё раз или собрать маршруты по каталогу без его пояснений.
        </EmptyState>
        <Skipped items={skipped.data ?? []} />
      </div>
    )
  }

  const byAgent = last?.status === 'succeeded' && strategies.data.some((version) => last.proposal_version_ids.includes(version.id))
  const comparison = compareStrategies(strategies.data, goal.data.variants, profile.data?.hours_per_week ?? null, todayIso())
  const overloaded = comparison.strategies.filter((item) => item.overloadHours > 0)
  const single = comparison.strategies.length === 1
  return (
    <div className="stack-lg">
      <PageHeader
        title={single ? 'Твой маршрут' : 'Сравни маршруты'}
        lead={`Цель: ${goal.data.title}. Выбранный маршрут потом можно перестроить, сделанное не пропадёт.`}
        action={
          // After the catalog or the profile changed, the routes proposed before stay as they were until rebuilt.
          <Button loading={start.isPending || propose.isPending} onClick={() => (byAgent ? start.mutate() : propose.mutate())}>
            Собрать заново
          </Button>
        }
      />
      {propose.isError && <Alert tone="error">{errorText(propose.error)}</Alert>}
      {Boolean(startError.data) && <Alert tone={isAgentNotNow(startError.data) ? 'info' : 'error'}>{errorText(startError.data)}</Alert>}
      <DomainSampleNotice />
      <TrackView event="route_viewed" properties={{ screen: 'strategies', routes_count: comparison.strategies.length, by_agent: byAgent }} />
      {byAgent && last.message && (
        <Card as="section" aria-label="Пояснение помощника">
          <h2>Почему такие маршруты</h2>
          <p className="pre-line">{last.message}</p>
        </Card>
      )}
      {!byAgent && <Alert>Маршруты собраны по каталогу без помощника, поэтому пояснения к выбору нет. Сроки и условия те же, что в каталоге.</Alert>}
      {(skipped.data ?? []).some((item) => skippedText(item) !== null) && (
        <Alert title={single ? 'Получился один маршрут' : 'Не все маршруты получились'}>
          <Skipped items={skipped.data ?? []} />
        </Alert>
      )}
      {overloaded.length > 0 && (
        <Alert tone="warning" title={overloaded.length === comparison.strategies.length ? 'Ни один маршрут не влезает в твои часы' : 'Часть маршрутов не влезает в твои часы'}>
          Можно <Link to="/profile">добавить часы в неделю</Link>, <Link to="/goal">убрать один из вариантов цели</Link> или после выбора попросить заменить шаг на более лёгкий.
        </Alert>
      )}
      {accept.isError && <Alert tone="error">{errorText(accept.error)}</Alert>}
      <StrategyComparison
        comparison={comparison}
        busyId={accept.isPending ? accept.variables.versionId : null}
        // The number of the accepted version the proposal was built on: the server refuses a stale choice.
        onChoose={(item) => accept.mutate({ versionId: item.version.id, basedOnNumber: item.version.based_on_number }, { onSuccess: () => navigate('/route') })}
      />
    </div>
  )
}
