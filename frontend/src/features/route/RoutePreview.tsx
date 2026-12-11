import { Check, Target, UserRound } from 'lucide-react'
import type { ReactNode } from 'react'

export interface PreviewBranch {
  icon: ReactNode
  title: string
  note: string
}

/**
 * The small drawn route of the prototype: where the person is, the goal, the branches of work and the first step.
 * Not a graph to work with: the full one is on the route screen.
 */
export function RoutePreview({ start, goal, branches, first, label }: { start: { title: string; note: string }; goal: { title: string; note: string }; branches: PreviewBranch[]; first?: { title: string; note: string } | null; label: string }) {
  return (
    <div className="path-map" role="img" aria-label={label}>
      <div className="path-card">
        <span className="path-icon" aria-hidden>
          <UserRound size={20} />
        </span>
        <span>
          <b>{start.title}</b>
          <small>{start.note}</small>
        </span>
      </div>
      <span className="path-link" aria-hidden />
      <div className="path-card path-card-goal">
        <span className="path-icon" aria-hidden>
          <Target size={20} />
        </span>
        <span>
          <b>{goal.title}</b>
          <small>{goal.note}</small>
        </span>
      </div>
      {branches.length > 0 && (
        <>
          <span className="path-link" aria-hidden />
          <div className="path-branches">
            {branches.map((branch) => (
              <div key={branch.title} className="path-branch">
                <span className="path-icon" aria-hidden>
                  {branch.icon}
                </span>
                <b>{branch.title}</b>
                <small>{branch.note}</small>
              </div>
            ))}
          </div>
        </>
      )}
      {first && (
        <>
          <span className="path-link" aria-hidden />
          <div className="path-card path-card-first">
            <span className="path-icon" aria-hidden>
              <Check size={18} />
            </span>
            <span>
              <b>{first.title}</b>
              <small>{first.note}</small>
            </span>
          </div>
        </>
      )}
    </div>
  )
}
