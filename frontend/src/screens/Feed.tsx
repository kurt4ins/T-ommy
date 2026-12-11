import { Bookmark, Search } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'

import { useCreateGoal, useFeed, useGoal, useProgramNames, useReact, useStartExploration, useStartGoalSuggestions } from '../api/hooks'
import type { FeedState, OpportunityKind, SuggestedGoal } from '../api/types'
import { isActive, isAgentNotNow, isRefused, refusalText } from '../domain/agent'
import { formatHours, plural } from '../domain/format'
import type { ProgramContext } from '../domain/opportunity'
import { OpportunityCard } from '../features/feed/OpportunityCard'
import { AgentStages } from '../features/route/AgentStages'
import { DomainSampleNotice } from '../layout/Shell'
import { Alert, Button, Card, LoadError, PageHeader, Spinner } from '../ui'
import { errorText } from '../ui/errors'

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
      <div className="grid3">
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

const FILTERS: { value: OpportunityKind | 'all'; label: string }[] = [
  { value: 'all', label: 'Все' },
  { value: 'course', label: 'Курсы' },
  { value: 'olympiad', label: 'Олимпиады' },
  { value: 'internship', label: 'Стажировки' },
  { value: 'exam', label: 'Экзамены' },
  { value: 'event', label: 'События' },
]

/** Real opportunities to react to, as the prototype's catalog: search, filters by kind, cards. Without a goal, reactions turn into goals. */
export function Feed() {
  const feed = useFeed()
  const goal = useGoal()
  const react = useReact()
  const names = useProgramNames()
  const [filter, setFilter] = useState<OpportunityKind | 'all'>('all')
  const [typed, setTyped] = useState('')
  const [search, setSearch] = useState('')
  const [onlyLiked, setOnlyLiked] = useState(false)
  if (feed.isPending) return <Spinner />
  if (feed.isError) return <LoadError error={feed.error} onRetry={() => void feed.refetch()} />
  const { items, reactions } = feed.data
  const hasGoal = Boolean(goal.data)
  const programs: ProgramContext | undefined = names.data ? { names: new Map(Object.entries(names.data)) } : undefined
  const reacted = Object.keys(reactions).length
  const needle = search.trim().toLowerCase()
  const entries = items.filter(
    (item) =>
      (filter === 'all' || item.kind === filter) &&
      (!onlyLiked || reactions[item.id] === 'like') &&
      (!needle || `${item.title} ${item.organization_name}`.toLowerCase().includes(needle)),
  )
  return (
    <>
      <PageHeader
        title="Возможности"
        lead={hasGoal ? 'Курсы, олимпиады и стажировки для твоего направления. Отмечай интересное: учтём при перестройке маршрута.' : 'Курсы, олимпиады и стажировки. Отмечай, что интересно, а что нет: по отметкам подберём цели.'}
        action={
          <Button variant="outline" aria-pressed={onlyLiked} onClick={() => setOnlyLiked(!onlyLiked)}>
            <Bookmark size={18} aria-hidden />
            {onlyLiked ? 'Все возможности' : 'Интересные'}
          </Button>
        }
      />
      <DomainSampleNotice />
      {goal.isSuccess && !hasGoal && <GoalSuggestions feed={feed.data} />}
      {react.isError && <Alert tone="error">{errorText(react.error)}</Alert>}
      <form
        className="row catalog-search"
        role="search"
        onSubmit={(event) => {
          event.preventDefault()
          setSearch(typed)
        }}
      >
        <label className="search grow">
          <Search size={20} aria-hidden />
          <input aria-label="Найти курс или стажировку" placeholder="Найти курс или стажировку" value={typed} onChange={(event) => setTyped(event.target.value)} />
        </label>
        <Button type="submit" variant="primary">
          Найти
        </Button>
      </form>
      <div className="filters" role="group" aria-label="Вид возможности">
        {FILTERS.map((item) => (
          <button key={item.value} type="button" className="chip" aria-pressed={filter === item.value} onClick={() => setFilter(item.value)}>
            {item.label}
          </button>
        ))}
      </div>
      <p className="muted catalog-count">
        {entries.length} {plural(entries.length, 'возможность', 'возможности', 'возможностей')} · из каталога проекта
        {reacted > 0 && ` · отмечено: ${reacted}, отмеченное с «Не моё» уходит из ленты`}
      </p>
      {entries.length === 0 ? (
        <div className="card empty empty-center">
          <Search size={30} aria-hidden />
          <h3>{items.length === 0 ? (reacted > 0 ? 'Ты отметил всё, что есть' : 'Не нашли подходящие варианты') : 'Ничего не нашли'}</h3>
          <p className="muted">{items.length === 0 ? 'Каталог обновляется сам. Загляни позже.' : 'Попробуй другой запрос или сбрось фильтр.'}</p>
        </div>
      ) : (
        <div className="grid3">
          {entries.map((item) => (
            <OpportunityCard key={item.id} item={item} programs={programs} reaction={reactions[item.id]} onReact={(reaction) => react.mutate({ opportunityId: item.id, reaction })} />
          ))}
        </div>
      )}
    </>
  )
}
