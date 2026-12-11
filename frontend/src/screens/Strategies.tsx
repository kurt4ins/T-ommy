import { Link, Navigate, useNavigate } from 'react-router-dom'

import { useAcceptedVersion, useBuildRun, useGoal, usePlanActions, useProfile, useProposeStrategies, useSkippedStrategies, useStrategies } from '../api/hooks'
import type { SkippedStrategy } from '../api/types'
import { compareStrategies } from '../domain/comparison'
import { todayIso } from '../domain/format'
import { strategyLabels } from '../domain/labels'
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
  const building = Boolean(run.data)
  const strategies = useStrategies(run.isSuccess && !building)
  const accepted = useAcceptedVersion()
  const skipped = useSkippedStrategies()
  const propose = useProposeStrategies()
  const { accept } = usePlanActions()

  if (goal.isPending || run.isPending || accepted.isPending) return <Spinner />
  if (goal.isError) return <LoadError error={goal.error} onRetry={() => void goal.refetch()} />
  if (!goal.data) return <Navigate to="/goal" replace />

  if (run.data) {
    return (
      <div className="stack-lg">
        <PageHeader title="Строим маршруты" lead="Обычно это занимает меньше минуты. Страницу можно не закрывать." />
        <DomainSampleNotice />
        <Card>
          <AgentStages run={run.data} />
        </Card>
      </div>
    )
  }
  if (strategies.isPending || propose.isPending) return <Spinner label="Строим маршруты" />
  if (strategies.isError) return <LoadError error={strategies.error} onRetry={() => void strategies.refetch()} />

  if (strategies.data.length === 0) {
    if (accepted.data && !propose.isError) return <Navigate to="/route" replace />
    return (
      <div className="stack">
        {propose.isError && <Alert tone="error">{errorText(propose.error)}</Alert>}
        <EmptyState
          title="Сейчас не удалось подготовить маршрут"
          action={
            <div className="row">
              <Button variant="primary" onClick={() => propose.mutate()}>
                Построить ещё раз
              </Button>
              <Link to="/goal" className="btn">
                Изменить цель
              </Link>
            </div>
          }
        >
          Каталог и профиль доступны. Попробуй ещё раз или измени цель.
        </EmptyState>
        <Skipped items={skipped.data ?? []} />
      </div>
    )
  }

  const comparison = compareStrategies(strategies.data, goal.data.variants, profile.data?.hours_per_week ?? null, todayIso())
  const overloaded = comparison.strategies.filter((item) => item.overloadHours > 0)
  const single = comparison.strategies.length === 1
  return (
    <div className="stack-lg">
      <PageHeader
        title={single ? 'Твой маршрут' : 'Сравни маршруты'}
        lead={`Цель: ${goal.data.title}. Выбранный маршрут потом можно перестроить, сделанное не пропадёт.`}
      />
      <DomainSampleNotice />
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
