import { useGoal, useOpportunity, useProgramNames } from '../../api/hooks'
import { outcomeLines } from '../../domain/opportunity'
import { track } from '../analytics/analytics'

/**
 * What the step gives when it works out, from the catalog: a skill, a certificate, an admission benefit.
 * For a benefit: who gets it, for which programs of the person's goal, and the exam score that confirms it.
 * Shows nothing while loading or when the catalog says nothing: the card is useful without it.
 */
export function StepGives({ opportunityId }: { opportunityId: string | null }) {
  const opportunity = useOpportunity(opportunityId)
  const names = useProgramNames()
  const goal = useGoal()
  if (!opportunity.data || !names.data) return null
  const mine = new Set((goal.data?.variants ?? []).flatMap((variant) => (variant.program_id ? [variant.program_id] : [])))
  const lines = outcomeLines(opportunity.data, { names: new Map(Object.entries(names.data)), mine: mine.size > 0 ? mine : undefined })
  if (lines.length === 0) return null
  return (
    <div className="metric">
      <dt>Что даёт</dt>
      <dd>
        <ul className="plain-list stack-sm">
          {lines.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
        {opportunity.data.url && (
          <a href={opportunity.data.url} target="_blank" rel="noreferrer" onClick={() => track('action_started', { kind: 'opened_source', step_kind: opportunity.data.kind })}>
            Открыть источник
          </a>
        )}
      </dd>
    </div>
  )
}
