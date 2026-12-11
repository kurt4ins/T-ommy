import { BookOpen, Briefcase, CalendarDays, ClipboardCheck, FolderGit2, ListChecks, NotebookPen, Trophy } from 'lucide-react'

import { EXAM_PREP, stepKindLabel } from '../../domain/labels'

const icons: Record<string, typeof Trophy> = {
  olympiad: Trophy,
  course: BookOpen,
  internship: Briefcase,
  exam: ClipboardCheck,
  event: CalendarDays,
  project: FolderGit2,
  [EXAM_PREP]: NotebookPen,
}

/** What kind of step this is: an icon with words, the same on a graph node, in the list and in the step card. */
export function StepKind({ kind }: { kind: string }) {
  const Icon = icons[kind] ?? ListChecks
  return (
    <span className="step-kind">
      <Icon size={14} aria-hidden />
      {stepKindLabel(kind)}
    </span>
  )
}
