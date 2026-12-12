import { formatDate, formatHours, lastDayOfWeek } from '../../domain/format'
import { type RouteNode, servesText, stepTimingText } from '../../domain/graph'
import { StepKind } from './StepKind'
import { StepStatusBadge } from './StepStatus'

/** The same content for a graph node and a list row, so the two views never disagree. */
export function StepSummary({ node }: { node: RouteNode }) {
  const { step } = node
  const serves = servesText(node.serves)
  return (
    <>
      <span className="row-between">
        <span className="step-node-meta">
          <StepKind kind={step.kind} />
        </span>
        <StepStatusBadge status={step.status} />
      </span>
      <span className="step-node-title">{step.title}</span>
      <span className="step-node-meta">{stepTimingText(node, formatDate, formatHours, lastDayOfWeek)}</span>
      {serves && <span className="step-node-serves">{serves}</span>}
    </>
  )
}
