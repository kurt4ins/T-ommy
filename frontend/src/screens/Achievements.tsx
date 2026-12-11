import { Award, Plus, X } from 'lucide-react'
import { type FormEvent, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'

import { useAchievementActions, useAchievementOptions, useAchievements } from '../api/hooks'
import type { Achievement, AchievementResult, Opportunity } from '../api/types'
import { readIntent } from '../features/onboarding/draft'
import { kindLabels, resultLabels, subjectLabel } from '../domain/labels'
import { formatDate } from '../domain/format'
import { StepCard } from '../features/route/StepCard'
import { TaskRow } from '../features/route/TaskRow'
import { usePlan } from '../features/route/usePlan'
import { DomainSampleNotice } from '../layout/Shell'
import { Alert, Badge, Button, Card, Choice, Field, LoadError, PageHeader, Sheet, Spinner } from '../ui'
import { errorText } from '../ui/errors'

/** What the achievement gives at admission, in words. Benefits tied to one program are counted on the admission screen. */
function benefitLines(achievement: Achievement): string[] {
  const lines = achievement.benefits.map((benefit) => {
    const confirm = benefit.confirm_min_score ? `, если подтвердить баллом ЕГЭ от ${benefit.confirm_min_score}` : ''
    if (benefit.type === 'admission_without_exams') return `Поступление без экзаменов${confirm}`
    if (benefit.type === 'exam_100' && benefit.subject) return `100 баллов по предмету «${subjectLabel(benefit.subject).toLowerCase()}»${confirm}`
    if (benefit.type === 'extra_points' && benefit.points) return `Дополнительные баллы при поступлении: ${benefit.points}`
    return null
  })
  return [...new Set(lines.filter((line): line is string => line !== null))]
}

function AddPanel({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [text, setText] = useState('')
  const [custom, setCustom] = useState('')
  const [picking, setPicking] = useState<Opportunity | null>(null)
  const achievements = useAchievements()
  const options = useAchievementOptions(text)
  const { add } = useAchievementActions()
  const taken = new Set(achievements.data?.map((item) => item.opportunity_id))

  function addCustom(event: FormEvent) {
    event.preventDefault()
    const title = custom.trim()
    if (!title) return
    add.mutate({ opportunity_id: null, title, result: 'participant' }, { onSuccess: () => setCustom('') })
  }

  return (
    <Sheet open={open} onClose={onClose} title={picking ? picking.title : 'Добавить достижение'} side>
      {picking ? (
        <Choice
          legend="С каким результатом"
          value={null}
          onChange={(result: AchievementResult) => {
            add.mutate({ opportunity_id: picking.id, title: null, result })
            setPicking(null)
          }}
          options={(Object.keys(resultLabels) as AchievementResult[]).map((value) => ({ value, label: resultLabels[value] }))}
        />
      ) : (
        <div className="stack">
          <Field label="Поиск по каталогу" type="search" value={text} onChange={(event) => setText(event.target.value)} placeholder="Например, олимпиада по информатике" />
          {options.isPending && <Spinner />}
          {options.isError && <LoadError error={options.error} onRetry={() => void options.refetch()} />}
          {options.data?.length === 0 && <p className="muted">Не нашли такого в каталоге. Добавь одной строкой ниже.</p>}
          <div>
            {options.data?.map((item) => (
              <div key={item.id} className="taskrow">
                <div className="grow">
                  <b>{item.title}</b>
                  <small>
                    {kindLabels[item.kind]} · {item.organization_name}
                  </small>
                </div>
                {taken.has(item.id) ? (
                  <Badge tone="success">Добавлено</Badge>
                ) : (
                  <Button size="sm" variant="outline" onClick={() => (item.kind === 'olympiad' ? setPicking(item) : add.mutate({ opportunity_id: item.id, title: null, result: 'participant' }))}>
                    <Plus size={16} aria-hidden />
                    Добавить
                  </Button>
                )}
              </div>
            ))}
          </div>
          <form className="row" onSubmit={addCustom}>
            <div className="grow">
              <Field label="Нет в каталоге? Впиши одной строкой" value={custom} onChange={(event) => setCustom(event.target.value)} maxLength={200} />
            </div>
            <Button type="submit" disabled={!custom.trim()} style={{ alignSelf: 'flex-end' }}>
              Добавить
            </Button>
          </form>
          {add.isError && <Alert tone="error">{errorText(add.error)}</Alert>}
        </div>
      )}
    </Sheet>
  )
}

function AchievementCard({ item, onRemove }: { item: Achievement; onRemove: () => void }) {
  const lines = benefitLines(item)
  return (
    <Card as="article" className="op-card" aria-label={item.title}>
      <div className="row-between">
        <span className="brandicon brandicon-olympiad" aria-hidden>
          <Award size={22} />
        </span>
        <Badge tone={item.step_id ? 'success' : item.opportunity_id ? 'neutral' : 'warning'}>{item.step_id ? 'Из маршрута' : item.opportunity_id ? 'Из каталога' : 'Записано тобой'}</Badge>
      </div>
      <h3>{item.title}</h3>
      <p className="muted">{item.result === 'score' ? 'Результат записан' : resultLabels[item.result]}</p>
      {lines.length > 0 && (
        <div className="row">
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
      <AddPanel open={adding} onClose={() => setAdding(false)} />
    </>
  )
}
