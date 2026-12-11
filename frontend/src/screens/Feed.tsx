import { ThumbsDown, ThumbsUp } from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'

import { useCreateGoal, useFeed, useGoal, useProgramNames, useReact, useStartExploration, useStartGoalSuggestions } from '../api/hooks'
import type { FeedState, Opportunity, Reaction, SuggestedGoal } from '../api/types'
import { isActive, isAgentNotNow, isRefused, refusalText } from '../domain/agent'
import { formatDate, formatHours, formatMoney, plural } from '../domain/format'
import { kindLabels } from '../domain/labels'
import { outcomeLines, type ProgramContext } from '../domain/opportunity'
import { AgentStages } from '../features/route/AgentStages'
import { DomainSampleNotice } from '../layout/Shell'
import { Alert, Badge, Button, Card, EmptyState, LoadError, PageHeader, Spinner } from '../ui'
import { errorText } from '../ui/errors'

function OpportunityCard({ item, programs, reaction, onReact }: { item: Opportunity; programs: ProgramContext | undefined; reaction: Reaction | undefined; onReact: (reaction: Reaction) => void }) {
  const gives = outcomeLines(item, programs)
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
      {gives.length > 0 && (
        <ul className="plain-list stack-sm">
          {gives.map((line) => (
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
              {goal.duration} · до {formatHours(goal.hours_per_week)} в неделю · всего {formatHours(goal.total_hours)}
              {goal.steps_with_unknown_hours > 0 && ` · у ${goal.steps_with_unknown_hours} ${plural(goal.steps_with_unknown_hours, 'шага', 'шагов', 'шагов')} часы неизвестны`}
            </p>
            {goal.why && <p>{goal.why}</p>}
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

/**
 * The way from reactions to a goal: how many reactions are left, the button that asks the agent,
 * its stages while it works, its "no" in its own words. Shown only to a person without a goal.
 */
function GoalSuggestions({ feed }: { feed: FeedState }) {
  const navigate = useNavigate()
  const start = useStartGoalSuggestions()
  const explore = useStartExploration()
  const { suggested_goals, reactions_needed, suggestions_run: run } = feed
  const startExploring = () => explore.mutate(undefined, { onSuccess: () => navigate('/strategies') })

  if (isActive(run)) {
    return (
      <Card as="section" aria-label="Подбираем цели">
        <h2>Подбираем цели по твоим отметкам</h2>
        <AgentStages run={run} />
      </Card>
    )
  }
  return (
    <div className="stack">
      {suggested_goals.length > 0 && <SuggestedGoals goals={suggested_goals} />}
      {start.isError && <Alert tone={isAgentNotNow(start.error) ? 'info' : 'error'}>{errorText(start.error)}</Alert>}
      {explore.isError && <Alert tone={isAgentNotNow(explore.error) ? 'info' : 'error'}>{errorText(explore.error)}</Alert>}
      {reactions_needed > 0 ? (
        <Alert>
          Ещё {reactions_needed} {plural(reactions_needed, 'отметка', 'отметки', 'отметок')}, и можно будет подобрать цели.
        </Alert>
      ) : (
        <Alert
          title={suggested_goals.length > 0 ? 'Отметил что-то новое?' : isRefused(run) ? 'Цели пока не подобраны' : 'Отметок хватает, чтобы подобрать цели'}
          action={
            <Button size="sm" variant={suggested_goals.length > 0 ? 'secondary' : 'primary'} loading={start.isPending} onClick={() => start.mutate()}>
              {suggested_goals.length > 0 || isRefused(run) ? 'Подобрать ещё раз' : 'Подобрать цели'}
            </Button>
          }
        >
          {suggested_goals.length > 0
            ? 'Цели можно подобрать заново с учётом новых отметок.'
            : isRefused(run)
              ? refusalText(run)
              : 'Помощник предложит две-три цели и покажет цену пути к каждой.'}
        </Alert>
      )}
      <Alert
        title="Пока не знаешь, чего хочешь?"
        action={
          <div className="row">
            <Button size="sm" loading={explore.isPending} onClick={startExploring}>
              Попробовать разное
            </Button>
            <Link to="/goal" className="btn btn-sm">
              Выбрать цель самому
            </Link>
          </div>
        }
      >
        Соберём короткий маршрут из лёгких шагов в разных направлениях, чтобы понять, что нравится.
      </Alert>
    </div>
  )
}

/** Real opportunities to react to. Without a goal, reactions turn into two or three suggested goals. */
export function Feed() {
  const feed = useFeed()
  const goal = useGoal()
  const react = useReact()
  const names = useProgramNames()
  if (feed.isPending) return <Spinner />
  if (feed.isError) return <LoadError error={feed.error} onRetry={() => void feed.refetch()} />
  const { items, reactions } = feed.data
  const hasGoal = Boolean(goal.data)
  const programs: ProgramContext | undefined = names.data ? { names: new Map(Object.entries(names.data)) } : undefined
  const reacted = Object.keys(reactions).length
  return (
    <div className="stack-lg">
      <PageHeader title="Возможности" lead={hasGoal ? 'Отмечай, что интересно: это учтём при следующей перестройке маршрута.' : 'Отмечай, что интересно, а что нет. По отметкам подберём цели.'} />
      <DomainSampleNotice />
      {goal.isSuccess && !hasGoal && <GoalSuggestions feed={feed.data} />}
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
            <OpportunityCard key={item.id} item={item} programs={programs} reaction={reactions[item.id]} onReact={(reaction) => react.mutate({ opportunityId: item.id, reaction })} />
          ))}
        </div>
      )}
    </div>
  )
}
