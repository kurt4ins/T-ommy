import { formatDate, formatHours } from '../../domain/format'
import { type RouteNode, servesText } from '../../domain/graph'
import { stepKindLabel } from '../../domain/labels'
import { StepStatusBadge } from './StepStatus'

/** The same content for a graph node and a list row, so the two views never disagree. */
export function StepSummary({ node }: { node: RouteNode }) {
  const { step } = node
  const serves = servesText(node.serves)
  return (
    <>
      <span className="row-between">
        <span className="step-node-meta">{stepKindLabel(step.kind)}</span>
        <StepStatusBadge status={step.status} />
      </span>
      <span className="step-node-title">{step.title}</span>
      <span className="step-node-meta">
        {step.deadline_on ? `Дедлайн ${formatDate(step.deadline_on)}` : `До ${formatDate(step.week_end)}`} · {formatHours(step.hours_planned)}
      </span>
      {serves && <span className="step-node-serves">{serves}</span>}
    </>
  )
}
