import { Check, Circle, LoaderCircle } from 'lucide-react'

import type { AgentRun } from '../../api/types'
import { stagesOf } from '../../domain/agent'
import { stageLabels } from '../../domain/labels'

/** Stages of an agent run as the person sees them: what is done, what is going on. No percentages, no raw reasoning. */
export function AgentStages({ run }: { run: AgentRun }) {
  return (
    <ol className="stage-list" aria-label="Этапы работы">
      {stagesOf(run.trigger).map((stage) => {
        const done = run.completed_stages.includes(stage)
        const current = run.current_stage === stage
        return (
          <li key={stage} className={`stage${done ? ' is-done' : ''}${current ? ' is-current' : ''}`} aria-current={current ? 'step' : undefined}>
            {done ? <Check size={18} aria-hidden /> : current ? <LoaderCircle size={18} className="spin" aria-hidden /> : <Circle size={18} aria-hidden />}
            <span>{stageLabels[stage]}</span>
            <span className="sr-only">{done ? ' (готово)' : current ? ' (идёт сейчас)' : ' (впереди)'}</span>
          </li>
        )
      })}
    </ol>
  )
}
