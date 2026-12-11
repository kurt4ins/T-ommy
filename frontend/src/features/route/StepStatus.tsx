import { Ban, Circle, CircleCheck, CircleDot, CircleX, SkipForward } from 'lucide-react'

import type { StepStatus } from '../../api/types'
import { statusLabels } from '../../domain/labels'
import { Badge, type Tone } from '../../ui'

const icons = { planned: Circle, in_progress: CircleDot, done: CircleCheck, failed: CircleX, skipped: SkipForward, not_needed: Ban } as const
const tones: Record<StepStatus, Tone> = { planned: 'neutral', in_progress: 'info', done: 'success', failed: 'error', skipped: 'neutral', not_needed: 'warning' }

/** Status as an icon with words: never colour alone. */
export function StepStatusBadge({ status }: { status: StepStatus }) {
  const Icon = icons[status]
  return (
    <Badge tone={tones[status]} icon={<Icon size={14} aria-hidden />}>
      {statusLabels[status]}
    </Badge>
  )
}
