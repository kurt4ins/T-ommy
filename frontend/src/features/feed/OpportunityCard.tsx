import { Award, BookOpen, Briefcase, CalendarCheck, FileCheck, ThumbsDown, ThumbsUp } from 'lucide-react'

import type { Opportunity, OpportunityKind, Reaction } from '../../api/types'
import { formatDate, formatHours, formatMoney } from '../../domain/format'
import { kindLabels } from '../../domain/labels'
import { outcomeLines, type ProgramContext } from '../../domain/opportunity'
import { Badge, Button, Card } from '../../ui'

const kindIcons: Record<OpportunityKind, typeof Award> = {
  olympiad: Award,
  course: BookOpen,
  internship: Briefcase,
  exam: FileCheck,
  event: CalendarCheck,
}

/** An opportunity as a card of the prototype's catalog: icon and kind, title, price and time, the source and the reactions. */
export function OpportunityCard({ item, programs, reaction, onReact }: { item: Opportunity; programs?: ProgramContext; reaction?: Reaction; onReact?: (reaction: Reaction) => void }) {
  const Icon = kindIcons[item.kind] ?? BookOpen
  const gives = outcomeLines(item, programs)
  const meta = [
    item.price === null ? 'Стоимость уточнить' : formatMoney(item.price),
    item.hours_per_week ? `${formatHours(item.hours_per_week)} в неделю` : item.hours_total ? formatHours(item.hours_total) : 'Нагрузка на сайте',
  ]
  return (
    <Card as="article" className="op-card" aria-label={item.title}>
      <div className="row-between">
        <span className={`brandicon brandicon-${item.kind}`} aria-hidden>
          <Icon size={22} />
        </span>
        <span className="row">
          {item.is_stale && <Badge tone="warning">Уточняется</Badge>}
          <Badge>{kindLabels[item.kind]}</Badge>
        </span>
      </div>
      <h3>{item.title}</h3>
      <div className="opmeta">
        <span>{meta[0]}</span>
        <span aria-hidden>·</span>
        <span>{meta[1]}</span>
      </div>
      {gives.length > 0 && <p className="caption">{gives.join(' · ')}</p>}
      <small className="muted">
        {item.organization_name}
        {item.deadline_on ? ` · срок ${formatDate(item.deadline_on)}` : ' · сроки уточняются'}
      </small>
      <div className="row-between op-actions">
        {item.url ? (
          <a className="btn btn-secondary btn-sm" href={item.url} target="_blank" rel="noreferrer">
            Подробнее
          </a>
        ) : (
          <span />
        )}
        {onReact && (
          <span className="row">
            <Button size="sm" variant="outline" aria-pressed={reaction === 'like'} onClick={() => onReact('like')}>
              <ThumbsUp size={16} aria-hidden />
              Интересно
            </Button>
            <Button size="sm" variant="outline" aria-label="Не моё" aria-pressed={reaction === 'dislike'} onClick={() => onReact('dislike')}>
              <ThumbsDown size={16} aria-hidden />
            </Button>
          </span>
        )}
      </div>
    </Card>
  )
}
