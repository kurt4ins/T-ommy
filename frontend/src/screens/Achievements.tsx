import { Award, Plus, X } from 'lucide-react'
import { useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'

import { useAchievementActions, useAchievements } from '../api/hooks'
import type { Achievement } from '../api/types'
import { readIntent } from '../features/onboarding/draft'
import { resultLabels } from '../domain/labels'
import { formatDate } from '../domain/format'
import { StepCard } from '../features/route/StepCard'
import { TaskRow } from '../features/route/TaskRow'
import { usePlan } from '../features/route/usePlan'
import { benefitLines } from '../domain/benefits'
import { AddAchievementPanel } from '../features/achievements/AddAchievementPanel'
import { DomainSampleNotice } from '../layout/Shell'
import { Alert, Badge, Button, Card, LoadError, PageHeader, Spinner } from '../ui'
import { errorText } from '../ui/errors'

/** What the achievement gives at admission, in words. Benefits tied to one program are counted on the admission screen. */
function AchievementCard({ item, onRemove }: { item: Achievement; onRemove: () => void }) {
  const lines = benefitLines(item)
  return (
    <Card as="article" className="op-card" aria-label={item.title}>
      <div className="row">
        <Badge tone={item.step_id ? 'success' : item.opportunity_id ? 'neutral' : 'warning'}>{item.step_id ? 'Из маршрута' : item.opportunity_id ? 'Из каталога' : 'Записано тобой'}</Badge>
      </div>
      <h3>{item.title}</h3>
      <p className="muted">{item.result === 'score' ? 'Результат записан' : resultLabels[item.result]}</p>
      {lines.length > 0 && (
        <div className="row benefit-badges">
          {lines.map((line) => (
            <Badge key={line} tone="brand">
              {line}
            </Badge>
          ))}
        </div>
      )}
      <div className="row-between op-actions">
        <small className="muted">{item.obtained_on ? formatDate(item.obtained_on) : ''}</small>
        {/* What a finished step of the plan gave stays: progress is never taken away. */}
        {!item.step_id && (
          <Button size="sm" variant="outline" aria-label={`Убрать: ${item.title}`} onClick={onRemove}>
            <X size={16} aria-hidden /> Убрать
          </Button>
        )}
      </div>
    </Card>
  )
}

/**
 * Achievements as the prototype shows them: cards of what the person has, and the finished steps of the route.
 * Right after the questionnaire the page is a step of it: "Дальше" leads on, the page can be skipped.
 */
export function Achievements() {
  const navigate = useNavigate()
  const location = useLocation()
  const onboarding = Boolean((location.state as { onboarding?: boolean } | null)?.onboarding)
  const [adding, setAdding] = useState(false)
  const achievements = useAchievements()
  const { remove } = useAchievementActions()
  const { accepted, model } = usePlan()
  const [selected, setSelected] = useState<string | null>(null)
  const next = () => navigate(readIntent() === 'college' ? '/feed' : '/')
  const done = model?.nodes.filter((node) => node.step.status === 'done') ?? []

  return (
    <>
      <PageHeader
        title="Достижения"
        lead={onboarding ? 'Отметь олимпиады и курсы, которые ты уже прошёл. Навыки и льготы подставим сами. Можно пропустить и вернуться позже.' : 'Собирай результаты учёбы, олимпиады и курсы. Они пригодятся в разных маршрутах.'}
        action={
          <div className="row">
            {onboarding && (
              <Button variant="ghost" onClick={next}>
                Пропустить
              </Button>
            )}
            <Button variant="primary" onClick={() => setAdding(true)}>
              <Plus size={18} aria-hidden /> Добавить достижение
            </Button>
          </div>
        }
      />
      <DomainSampleNotice />
      {achievements.isPending && <Spinner />}
      {achievements.isError && <LoadError error={achievements.error} onRetry={() => void achievements.refetch()} />}
      {remove.isError && <Alert tone="error">{errorText(remove.error)}</Alert>}
      {achievements.data?.length === 0 && (
        <div className="card empty empty-center">
          <Award size={30} aria-hidden />
          <h3>Пока пусто</h3>
          <p className="muted">Это нормально: маршрут построится с начального уровня.</p>
        </div>
      )}
      <div className="grid3">
        {achievements.data?.map((item) => (
          <AchievementCard key={item.id} item={item} onRemove={() => remove.mutate(item.id)} />
        ))}
      </div>
      {onboarding && (
        <div className="row onboarding-next">
          <Button variant="primary" size="lg" onClick={next}>
            Дальше
          </Button>
        </div>
      )}
      {accepted.data && model && (
        <>
          <div className="section-title">
            <h2>Выполненные шаги</h2>
          </div>
          <section className="card">
            {done.length === 0 && <p className="muted">Пока нет завершённых шагов.</p>}
            {done.map((node) => (
              <TaskRow key={node.id} node={node} onOpen={setSelected} />
            ))}
          </section>
          <StepCard node={model.nodes.find((node) => node.id === selected) ?? null} onClose={() => setSelected(null)} />
        </>
      )}
      <AddAchievementPanel open={adding} onClose={() => setAdding(false)} />
    </>
  )
}
