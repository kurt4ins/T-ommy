import { ArrowRight, CircleCheck } from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'

import { usePlanActions, useReplanProposal } from '../api/hooks'
import { plural } from '../domain/format'
import { diffLabels } from '../domain/labels'
import { viewReplan } from '../domain/replan'
import { StepStatusBadge } from '../features/route/StepStatus'
import { DomainSampleNotice } from '../layout/Shell'
import { Alert, Badge, Button, Card, EmptyState, LoadError, PageHeader, Spinner } from '../ui'
import { errorText } from '../ui/errors'

/** A proposed new version of the route: what changed, what stays, accept or reject. */
export function Replan() {
  const navigate = useNavigate()
  const proposal = useReplanProposal()
  const { accept, reject } = usePlanActions()

  if (proposal.isPending) return <Spinner />
  if (proposal.isError) return <LoadError error={proposal.error} onRetry={() => void proposal.refetch()} />
  const version = proposal.data
  const failure = accept.error ?? reject.error
  if (!version?.diff) {
    return (
      <div className="stack">
        {failure && <Alert tone="warning">{errorText(failure)}</Alert>}
        <EmptyState title="Новых предложений нет" action={<Link to="/route" className="btn btn-primary">К маршруту</Link>}>
          Когда изменятся условия или ты сообщишь что-то новое, здесь появится новая версия маршрута.
        </EmptyState>
      </div>
    )
  }

  const view = viewReplan(version.diff)
  const busy = accept.isPending || reject.isPending
  return (
    <div className="stack-lg">
      <PageHeader title="Изменились условия" lead="Подготовили другой маршрут. Текущий действует, пока ты не примешь новый." />
      <DomainSampleNotice />
      <Card className="stack-sm">
        <h3>Что произошло</h3>
        <p>{version.diff.reason ?? version.summary}</p>
        {version.diff.source_url && (
          <a href={version.diff.source_url} target="_blank" rel="noreferrer">
            Открыть источник
          </a>
        )}
      </Card>
      <div className="two-cols">
        <Card className="stack">
          <h3>Что изменится</h3>
          {view.changed.length === 0 && <p className="muted">Шаги остаются прежними.</p>}
          <ul className="diff-list">
            {view.changed.map((item) => (
              <li key={`${item.kind}-${item.step_id}`} className="diff-item">
                <div className="row-between">
                  <strong>{item.title}</strong>
                  <Badge tone={item.kind === 'added' ? 'info' : 'warning'}>{diffLabels[item.kind]}</Badge>
                </div>
                {(item.beforeText || item.afterText) && (
                  <div className="diff-change">
                    {item.beforeText && (
                      <span className="diff-before">
                        <span className="sr-only">Было: </span>
                        {item.beforeText}
                      </span>
                    )}
                    {item.beforeText && item.afterText && <ArrowRight size={14} aria-hidden />}
                    {item.afterText && (
                      <span>
                        <span className="sr-only">Стало: </span>
                        {item.afterText}
                      </span>
                    )}
                  </div>
                )}
              </li>
            ))}
          </ul>
        </Card>
        <Card className="stack">
          <h3>Что сохраняется</h3>
          {view.keptDone.length > 0 && (
            <div className="stack-sm">
              <p className="row">
                <CircleCheck size={18} aria-hidden />
                <span>
                  {view.keptDone.length} {plural(view.keptDone.length, 'выполненный шаг остаётся', 'выполненных шага остаются', 'выполненных шагов остаются')} в достижениях
                </span>
              </p>
              <ul className="diff-list">
                {view.keptDone.map((item) => (
                  <li key={item.step_id} className="diff-item">
                    {item.title}
                  </li>
                ))}
              </ul>
            </div>
          )}
          {view.keptOpen.length > 0 && (
            <div className="stack-sm">
              <p className="caption">Без изменений</p>
              <ul className="diff-list">
                {view.keptOpen.map((item) => (
                  <li key={item.step_id} className="diff-item">
                    <div className="row-between">
                      <span>{item.title}</span>
                      <StepStatusBadge status={item.status} />
                    </div>
                  </li>
                ))}
              </ul>
            </div>
          )}
          {view.keptDone.length === 0 && view.keptOpen.length === 0 && <p className="muted">Все шаги затронуты изменением.</p>}
        </Card>
      </div>
      {failure && <Alert tone="error">{errorText(failure)}</Alert>}
      <div className="row">
        <Button
          variant="primary"
          size="lg"
          loading={accept.isPending}
          disabled={busy}
          onClick={() => accept.mutate({ versionId: version.id, basedOnNumber: version.based_on_number }, { onSuccess: () => navigate('/route') })}
        >
          Принять новый маршрут
        </Button>
        <Button size="lg" loading={reject.isPending} disabled={busy} onClick={() => reject.mutate(version.id, { onSuccess: () => navigate('/route') })}>
          Оставить как есть
        </Button>
      </div>
    </div>
  )
}
