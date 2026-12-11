import { Plus, X } from 'lucide-react'
import { type FormEvent, useState } from 'react'
import { useNavigate } from 'react-router-dom'

import { useAchievementActions, useAchievementOptions, useAchievements } from '../api/hooks'
import type { Achievement, AchievementResult, Opportunity } from '../api/types'
import { readIntent } from '../features/onboarding/draft'
import { kindLabels, resultLabels, subjectLabel } from '../domain/labels'
import { DomainSampleNotice } from '../layout/Shell'
import { Alert, Badge, Button, Card, Choice, EmptyState, Field, LoadError, PageHeader, Sheet, Spinner } from '../ui'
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

/** "What you already have": pick from the catalogue, nothing to rate or describe. Can be skipped. */
export function Achievements() {
  const navigate = useNavigate()
  const [text, setText] = useState('')
  const [custom, setCustom] = useState('')
  const [picking, setPicking] = useState<Opportunity | null>(null)
  const achievements = useAchievements()
  const options = useAchievementOptions(text)
  const { add, remove } = useAchievementActions()
  const next = () => navigate(readIntent() === 'college' ? '/feed' : '/')
  const taken = new Set(achievements.data?.map((item) => item.opportunity_id))

  function addCustom(event: FormEvent) {
    event.preventDefault()
    const title = custom.trim()
    if (!title) return
    add.mutate({ opportunity_id: null, title, result: 'participant' }, { onSuccess: () => setCustom('') })
  }

  return (
    <div className="stack-lg">
      <PageHeader
        title="Что уже было"
        lead="Отметь олимпиады и курсы, которые ты уже прошёл. Навыки и льготы подставим сами. Можно пропустить и вернуться позже."
        action={<Button variant="ghost" onClick={next}>Пропустить</Button>}
      />
      <DomainSampleNotice />
      <div className="two-cols">
        <Card className="stack">
          <h3>Из каталога</h3>
          <Field label="Поиск" type="search" value={text} onChange={(event) => setText(event.target.value)} placeholder="Например, олимпиада по информатике" />
          {options.isPending && <Spinner />}
          {options.isError && <LoadError error={options.error} onRetry={() => void options.refetch()} />}
          {options.data?.length === 0 && <p className="muted">Не нашли такого в каталоге. Добавь одной строкой ниже.</p>}
          <ul className="option-list">
            {options.data?.map((item) => (
              <li key={item.id} className="option">
                <div className="grow">
                  <div className="option-title">{item.title}</div>
                  <div className="caption">
                    {kindLabels[item.kind]} · {item.organization_name}
                  </div>
                </div>
                {taken.has(item.id) ? (
                  <Badge tone="success">Добавлено</Badge>
                ) : (
                  <Button size="sm" onClick={() => (item.kind === 'olympiad' ? setPicking(item) : add.mutate({ opportunity_id: item.id, title: null, result: 'participant' }))}>
                    <Plus size={16} aria-hidden />
                    Добавить
                  </Button>
                )}
              </li>
            ))}
          </ul>
          <form className="row" onSubmit={addCustom}>
            <div className="grow">
              <Field label="Нет в каталоге? Впиши одной строкой" value={custom} onChange={(event) => setCustom(event.target.value)} maxLength={200} />
            </div>
            <Button type="submit" disabled={!custom.trim()} style={{ alignSelf: 'flex-end' }}>
              Добавить
            </Button>
          </form>
          {(add.isError || remove.isError) && <Alert tone="error">{errorText(add.error ?? remove.error)}</Alert>}
        </Card>
        <div className="stack">
          {achievements.isPending && <Spinner />}
          {achievements.isError && <LoadError error={achievements.error} onRetry={() => void achievements.refetch()} />}
          {achievements.data?.length === 0 && <EmptyState title="Пока пусто">Это нормально: маршрут построится с начального уровня.</EmptyState>}
          {achievements.data && achievements.data.length > 0 && (
            <Card className="stack">
              <h3>Твои достижения</h3>
              <ul className="option-list">
                {achievements.data.map((item) => (
                  <li key={item.id} className="option">
                    <div className="grow">
                      <div className="option-title">{item.title}</div>
                      <div className="caption">{item.result === 'score' ? 'Результат записан' : resultLabels[item.result]}</div>
                      {benefitLines(item).map((line) => (
                        <div key={line} className="caption">
                          {line}
                        </div>
                      ))}
                    </div>
                    {/* What a finished step of the plan gave stays: progress is never taken away. */}
                    {item.step_id ? (
                      <Badge>Из маршрута</Badge>
                    ) : (
                      <button type="button" className="icon-btn" aria-label={`Убрать: ${item.title}`} onClick={() => remove.mutate(item.id)}>
                        <X size={18} aria-hidden />
                      </button>
                    )}
                  </li>
                ))}
              </ul>
            </Card>
          )}
          <Button variant="primary" size="lg" onClick={next}>
            Дальше
          </Button>
        </div>
      </div>
      <Sheet open={picking !== null} onClose={() => setPicking(null)} title={picking?.title ?? ''}>
        <Choice
          legend="С каким результатом"
          value={null}
          onChange={(result: AchievementResult) => {
            if (picking) add.mutate({ opportunity_id: picking.id, title: null, result })
            setPicking(null)
          }}
          options={(Object.keys(resultLabels) as AchievementResult[]).map((value) => ({ value, label: resultLabels[value] }))}
        />
      </Sheet>
    </div>
  )
}
