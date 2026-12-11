import { type RouteModel, orderForList } from '../../domain/graph'
import { StepSummary } from './StepSummary'

/** The route as a list: the default on phones and the fallback when the graph cannot be laid out. */
export function StepList({ model, onSelect }: { model: RouteModel; onSelect: (stepId: string) => void }) {
  return (
    <ol className="step-list" aria-label="Шаги маршрута">
      {orderForList(model).map((node) => (
        <li key={node.id}>
          <button type="button" className={`step-row is-${node.step.status}${node.shared ? ' is-shared' : ''}${node.step.status === 'not_needed' ? ' is-muted' : ''}`} onClick={() => onSelect(node.id)}>
            <StepSummary node={node} />
          </button>
        </li>
      ))}
    </ol>
  )
}
