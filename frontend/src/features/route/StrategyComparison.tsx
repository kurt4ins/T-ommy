import { PlanCaveats } from './PlanCaveats'
import { TriangleAlert } from 'lucide-react'
import type { ReactNode } from 'react'

import type { Comparison, StrategySummary } from '../../domain/comparison'
import { formatDate, formatHours, formatMoney, formatShare, plural } from '../../domain/format'
import { strategyLabels } from '../../domain/labels'
import { Badge, Button, Card } from '../../ui'

function Metric({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="metric">
      <dt>{label}</dt>
      <dd>{children}</dd>
    </div>
  )
}

function StrategyCard({ item, comparison, onChoose, busy }: { item: StrategySummary; comparison: Comparison; onChoose: (item: StrategySummary) => void; busy: boolean }) {
  const { version } = item
  const name = strategyLabels[version.strategy]
  return (
    <Card as="article" className="strategy-card" aria-label={name}>
      <div className="stack-sm">
        <div className="row-between">
          <h3>{name}</h3>
          {item.conditional && (
            <Badge tone="warning" icon={<TriangleAlert size={14} aria-hidden />}>
              Условный
            </Badge>
          )}
        </div>
        {version.summary && <p className="muted">{version.summary}</p>}
      </div>
      <dl className="metric-list">
        <Metric label="Нагрузка">
          {item.hoursPerWeek === null ? (
            <span className="muted">Неизвестно</span>
          ) : (
            <>
              {/* Zero with unknown steps is not "no load": it is "nobody has counted". */}
              {item.hoursPerWeek === 0 && item.hoursUnknownSteps > 0 ? (
                <span className="metric-value">Не оценена</span>
              ) : (
                <>
                  <span className="metric-value">до {formatHours(item.hoursPerWeek)} в неделю</span>
                  <span className="muted">
                    В самую загруженную неделю{item.hoursAverage !== null && item.hoursAverage !== item.hoursPerWeek ? `, в среднем ${formatHours(item.hoursAverage)}` : ''}
                  </span>
                </>
              )}
              {item.hoursUnknownSteps > 0 && (
                <span className="muted">
                  Без {item.hoursUnknownSteps} {plural(item.hoursUnknownSteps, 'шага', 'шагов', 'шагов')}, время которых не оценено
                </span>
              )}
              {comparison.leastHours.includes(version.id) && <Badge tone="success">Меньше всего</Badge>}
              {item.overloadHours > 0 && (
                <Badge tone="error" icon={<TriangleAlert size={14} aria-hidden />}>
                  На {formatHours(item.overloadHours)} больше, чем у тебя есть
                </Badge>
              )}
            </>
          )}
        </Metric>
        <Metric label="Деньги">
          {item.money === null ? (
            <span className="muted">Неизвестно</span>
          ) : (
            <>
              <span className="metric-value">{formatMoney(item.money)}</span>
              {comparison.leastMoney.includes(version.id) && item.money > 0 && <Badge tone="success">Дешевле всего</Badge>}
            </>
          )}
        </Metric>
        <Metric label="Ближайшие дедлайны">
          {item.nearestDeadlines.length === 0 ? (
            <span className="muted">Шагов с жёстким сроком нет</span>
          ) : (
            <ul className="plain-list stack-sm">
              {item.nearestDeadlines.map((deadline) => (
                <li key={deadline.step_id}>
                  <strong>{formatDate(deadline.date, false)}</strong> · {deadline.title}
                </li>
              ))}
            </ul>
          )}
        </Metric>
        <Metric label="Риск">{item.risk ? <span>{item.risk}</span> : <span className="muted">Оценки риска нет</span>}</Metric>
        {comparison.sharedMatters && (
          <Metric label="Общие шаги">
            <span className="metric-value">{formatShare(item.sharedShare)}</span>
            <span className="muted">
              {item.sharedSteps} из {item.totalSteps} {plural(item.totalSteps, 'шага', 'шагов', 'шагов')} работают сразу на несколько вариантов цели. Это не шанс поступления, а то, сколько работы
              пригодится для нескольких вузов сразу
            </span>
            {comparison.mostShared.includes(version.id) && <Badge tone="brand">Больше всего</Badge>}
          </Metric>
        )}
        {item.unconfirmedFacts.length > 0 && (
          <Metric label="Ждёт подтверждения">
            <ul className="plain-list stack-sm">
              {item.unconfirmedFacts.map((fact) => (
                <li key={fact}>{fact}</li>
              ))}
            </ul>
          </Metric>
        )}
      </dl>
      <PlanCaveats metrics={version.metrics} />
      <Button variant="primary" loading={busy} onClick={() => onChoose(item)}>
        Выбрать этот маршрут
      </Button>
    </Card>
  )
}

/** The proposed strategies side by side; on a phone they stack. */
export function StrategyComparison({ comparison, onChoose, busyId }: { comparison: Comparison; onChoose: (item: StrategySummary) => void; busyId: string | null }) {
  return (
    <div className="compare-grid">
      {comparison.strategies.map((item) => (
        <StrategyCard key={item.version.id} item={item} comparison={comparison} onChoose={onChoose} busy={busyId === item.version.id} />
      ))}
    </div>
  )
}
