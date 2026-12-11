import { Link, Navigate, useNavigate } from 'react-router-dom'

import { useAcceptedVersion, useBuildRun, useGoal, usePlanActions, useProfile, useStrategies } from '../api/hooks'
import { compareStrategies } from '../domain/comparison'
import { todayIso } from '../domain/format'
import { AgentStages } from '../features/route/AgentStages'
import { StrategyComparison } from '../features/route/StrategyComparison'
import { DomainSampleNotice } from '../layout/Shell'
import { Alert, Card, EmptyState, LoadError, PageHeader, Spinner } from '../ui'
import { errorText } from '../ui/errors'

/** Two or three proposed routes to the same goal, compared before the person picks one. */
export function Strategies() {
  const navigate = useNavigate()
  const goal = useGoal()
  const profile = useProfile()
  const run = useBuildRun()
  const building = Boolean(run.data)
  const strategies = useStrategies(run.isSuccess && !building)
  const accepted = useAcceptedVersion()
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
  if (strategies.isPending) return <Spinner />
  if (strategies.isError) return <LoadError error={strategies.error} onRetry={() => void strategies.refetch()} />

  if (strategies.data.length === 0) {
    if (accepted.data) return <Navigate to="/route" replace />
    return (
      <EmptyState title="Сейчас не удалось подготовить маршрут" action={<Link to="/goal" className="btn">Изменить цель</Link>}>
        Каталог и профиль доступны. Попробуй позже или измени цель.
      </EmptyState>
    )
  }

  const comparison = compareStrategies(strategies.data, goal.data.variants, profile.data?.hours_per_week ?? null, todayIso())
  const overloaded = comparison.strategies.filter((item) => item.overloadHours > 0)
  return (
    <div className="stack-lg">
      <PageHeader title="Сравни маршруты" lead={`Цель: ${goal.data.title}. Выбранный маршрут потом можно перестроить, сделанное не пропадёт.`} />
      <DomainSampleNotice />
      {overloaded.length > 0 && (
        <Alert tone="warning" title={overloaded.length === comparison.strategies.length ? 'Ни один маршрут не влезает в твои часы' : 'Часть маршрутов не влезает в твои часы'}>
          Можно <Link to="/profile">добавить часы в неделю</Link>, <Link to="/goal">убрать один из вариантов цели</Link> или после выбора попросить заменить шаг на более лёгкий.
        </Alert>
      )}
      {accept.isError && <Alert tone="error">{errorText(accept.error)}</Alert>}
      <StrategyComparison
        comparison={comparison}
        busyId={accept.isPending ? accept.variables.versionId : null}
        onChoose={(item) => accept.mutate({ versionId: item.version.id, basedOnNumber: null }, { onSuccess: () => navigate('/route') })}
      />
    </div>
  )
}
