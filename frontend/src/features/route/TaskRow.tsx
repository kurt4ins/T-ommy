import { Check, ChevronRight } from 'lucide-react'

import { usePlanActions } from '../../api/hooks'
import { formatHours } from '../../domain/format'
import type { RouteNode } from '../../domain/graph'
import { stepKindLabel } from '../../domain/labels'

/**
 * A step as one row, like the task rows of the prototype: a round check, the title, what it is and how long.
 * The check marks an open step done at once; the details (result, hours, feedback) are in the step card.
 */
export function TaskRow({ node, blocked = false, onOpen }: { node: RouteNode; blocked?: boolean; onOpen: (id: string) => void }) {
  const { setProgress } = usePlanActions()
  const { step } = node
  const done = step.status === 'done'
  const open = step.status === 'planned' || step.status === 'in_progress'
  return (
    <div className="taskrow">
      <button
        type="button"
        className={`task-check${done ? ' done' : ''}`}
        aria-label={done ? `Выполнено: ${step.title}` : `Отметить выполненным: ${step.title}`}
        title={blocked ? 'Сначала заверши предыдущие шаги' : undefined}
        disabled={!open || setProgress.isPending}
        onClick={() => setProgress.mutate({ stepId: step.id, body: { status: 'done', result: null, score: null, comment: null, actual_hours: null, feedback: null } })}
      >
        {done && <Check size={16} aria-hidden />}
      </button>
      <div className="grow">
        <button type="button" className="linkbutton taskrow-title" onClick={() => onOpen(step.id)}>
          <b>{step.title}</b>
        </button>
        <small>
          {stepKindLabel(step.kind)}
          {node.hoursUnknown ? ' · время не оценено' : ` · ${formatHours(step.hours_planned)}`}
          {blocked && open && ' · Есть зависимости'}
        </small>
      </div>
      <button type="button" className="icon-btn taskrow-more" aria-label={`Подробнее: ${step.title}`} onClick={() => onOpen(step.id)}>
        <ChevronRight size={16} aria-hidden />
      </button>
    </div>
  )
}
