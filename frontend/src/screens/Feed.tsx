import { ThumbsDown, ThumbsUp } from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'

import { useCreateGoal, useFeed, useGoal, useReact } from '../api/hooks'
import { backend } from '../api/index'
import type { Opportunity, Reaction, SuggestedGoal } from '../api/types'
import { formatDate, formatHours, formatMoney, plural } from '../domain/format'
import { kindLabels } from '../domain/labels'
import { outcomeLines } from '../domain/opportunity'
import { DomainSampleNotice } from '../layout/Shell'
import { Alert, Badge, Button, Card, EmptyState, LoadError, PageHeader, Spinner } from '../ui'
import { errorText } from '../ui/errors'

function OpportunityCard({ item, reaction, onReact }: { item: Opportunity; reaction: Reaction | undefined; onReact: (reaction: Reaction) => void }) {
  return (
    <Card as="article" className="feed-card" aria-label={item.title}>
      <div className="row-between">
        <Badge>{kindLabels[item.kind]}</Badge>
        {item.is_stale && <Badge tone="warning">Уточняется</Badge>}
      </div>
      <div>
        <h3>{item.title}</h3>
        <p className="caption">{item.organization_name}</p>
      </div>
      {outcomeLines(item).length > 0 && (
        <ul className="plain-list stack-sm">
          {outcomeLines(item).map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
      )}
      <p className="caption">
        {[
          item.deadline_on ? `Срок: ${formatDate(item.deadline_on)}` : null,
          item.hours_per_week ? `${formatHours(item.hours_per_week)} в неделю` : null,
          item.hours_per_week === null && item.hours_total ? `${formatHours(item.hours_total)} всего` : null,
          item.price === null ? null : formatMoney(item.price),
          item.verified_at ? `Проверено ${formatDate(item.verified_at)}` : null,
        ]
          .filter(Boolean)
          .join(' · ')}
      </p>
      {item.url && (
        <a href={item.url} target="_blank" rel="noreferrer">
          Открыть источник
        </a>
      )}
      <div className="row">
        <Button size="sm" aria-pressed={reaction === 'like'} onClick={() => onReact('like')}>
          <ThumbsUp size={16} aria-hidden />
          Интересно
        </Button>
        <Button size="sm" aria-pressed={reaction === 'dislike'} onClick={() => onReact('dislike')}>
          <ThumbsDown size={16} aria-hidden />
          Не моё
        </Button>
      </div>
    </Card>
  )
}

function SuggestedGoals({ goals }: { goals: SuggestedGoal[] }) {
  const navigate = useNavigate()
  const createGoal = useCreateGoal()
  return (
    <section className="stack" aria-label="Предложенные цели">
      <div>
        <h2>Похоже, тебе подойдёт</h2>
        <p className="lead">Цели подобраны по твоим реакциям. У каждой видна цена пути. Выбери одну, и построим маршруты.</p>
      </div>
      {createGoal.isError && <Alert tone="error">{errorText(createGoal.error)}</Alert>}
      <div className="grid-cards">
        {goals.map((goal) => (
          <Card key={goal.id} as="article" className="feed-card" aria-label={goal.title}>
            <h3>{goal.title}</h3>
            <p className="caption">
              {goal.duration} · {formatHours(goal.hours_per_week)} в неделю
            </p>
            <ul className="plain-list stack-sm">
              {goal.key_steps.map((step) => (
                <li key={step}>{step}</li>
              ))}
            </ul>
            <div className="row">
              <Button
                variant="primary"
                loading={createGoal.isPending && createGoal.variables.title === goal.title}
                disabled={createGoal.isPending}
                onClick={() =>
                  createGoal.mutate(
                    { type: goal.type, title: goal.title, program_ids: goal.program_ids, opportunity_id: goal.opportunity_id },
                    { onSuccess: () => navigate('/strategies') },
                  )
                }
              >
                Выбрать цель
              </Button>
            </div>
          </Card>
        ))}
      </div>
    </section>
  )
}

/** Real opportunities to react to. Without a goal, reactions turn into two or three suggested goals. */
export function Feed() {
  const feed = useFeed()
  const goal = useGoal()
  const react = useReact()
  if (feed.isPending) return <Spinner />
  if (feed.isError) return <LoadError error={feed.error} onRetry={() => void feed.refetch()} />
  const { items, reactions, suggested_goals, reactions_needed } = feed.data
  const hasGoal = Boolean(goal.data)
  const suggestionsPending = backend.pending.goalSuggestions
  const reacted = Object.keys(reactions).length
  return (
    <div className="stack-lg">
      <PageHeader title="Возможности" lead={hasGoal ? 'Отмечай, что интересно: это учтём при следующей перестройке маршрута.' : suggestionsPending ? 'Отмечай, что интересно, а что нет.' : 'Отмечай, что интересно, а что нет. По реакциям предложим цели.'} />
      <DomainSampleNotice />
      {!hasGoal && suggested_goals.length > 0 && <SuggestedGoals goals={suggested_goals} />}
      {!hasGoal && suggestionsPending && (
        <Alert title="Цели по реакциям пока не предлагаем" action={<Link to="/goal" className="btn btn-sm">Выбрать цель</Link>}>
          Эта часть ещё не подключена. Реакции сохраняются и пригодятся позже, а цель можно выбрать самому.
        </Alert>
      )}
      {!hasGoal && !suggestionsPending && suggested_goals.length === 0 && reactions_needed > 0 && (
        <Alert>
          Ещё {reactions_needed} {plural(reactions_needed, 'реакция', 'реакции', 'реакций')}, и предложим цели.
        </Alert>
      )}
      {react.isError && <Alert tone="error">{errorText(react.error)}</Alert>}
      {reacted > 0 && items.length > 0 && (
        <p className="caption">
          Уже отмечено: {reacted}. Отмеченное из ленты уходит, чтобы не показывать одно и то же.
        </p>
      )}
      {items.length === 0 ? (
        <EmptyState title={reacted > 0 ? 'Ты отметил всё, что есть' : 'Не нашли подходящие варианты'}>Каталог обновляется сам. Загляни позже.</EmptyState>
      ) : (
        <div className="grid-cards">
          {items.map((item) => (
            <OpportunityCard key={item.id} item={item} reaction={reactions[item.id]} onReact={(reaction) => react.mutate({ opportunityId: item.id, reaction })} />
          ))}
        </div>
      )}
    </div>
  )
}
