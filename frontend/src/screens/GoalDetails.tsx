import { Award } from 'lucide-react'
import { useState } from 'react'
import { Link, Navigate, useNavigate } from 'react-router-dom'

import { useAchievements, useAdmission, useGoal, useStartBuild } from '../api/hooks'
import { requiredSubjects } from '../domain/admission'
import { plural } from '../domain/format'
import { AddAchievementPanel } from '../features/achievements/AddAchievementPanel'
import { Scores } from '../features/admission/Scores'
import { Button, Card, LoadError, PageHeader, Spinner } from '../ui'

/**
 * The step right after a university goal is chosen, before the routes are built: scores and olympiad diplomas.
 * Nothing here is required. A score makes the admission forecast exact, a final score takes the subject
 * off the route, and a diploma may give a benefit. Skipping builds the routes all the same.
 */
export function GoalDetails() {
  const navigate = useNavigate()
  const goal = useGoal()
  const admission = useAdmission()
  const achievements = useAchievements()
  const start = useStartBuild()
  const [adding, setAdding] = useState(false)

  if (goal.isPending) return <Spinner />
  if (goal.isError) return <LoadError error={goal.error} onRetry={() => void goal.refetch()} />
  if (!goal.data) return <Navigate to="/goal" replace />
  if (goal.data.type !== 'university') return <Navigate to="/strategies" replace />

  // The routes are built once the person is done here; the next screen shows the progress or why the agent said no.
  const build = () => start.mutate(undefined, { onSettled: () => navigate('/strategies') })
  const diplomas = achievements.data?.length ?? 0
  const required = admission.data ? requiredSubjects(admission.data.map((item) => item.result)) : []

  return (
    <div className="stack-lg">
      <PageHeader
        title="Уточни прогноз"
        lead="Шаг необязательный. По баллам видно, сколько не хватает до проходного прошлого года. Итоговый балл ЕГЭ убирает из маршрута подготовку по предмету, а диплом олимпиады может дать льготу."
      />
      {admission.isPending && <Spinner />}
      {admission.isError && <LoadError error={admission.error} onRetry={() => void admission.refetch()} />}
      {admission.data && <Scores required={required} />}
      <Card className="stack">
        <div className="row-between">
          <div>
            <h2>Дипломы олимпиад</h2>
            <p className="muted">
              {diplomas > 0
                ? `Добавлено: ${diplomas} ${plural(diplomas, 'достижение', 'достижения', 'достижений')}. Льготы по ним посчитаются на экране «Поступление».`
                : 'Если ты уже призёр или победитель олимпиады, добавь её: она может дать 100 баллов или поступление без экзаменов.'}
            </p>
          </div>
          <Button variant="outline" onClick={() => setAdding(true)}>
            <Award size={18} aria-hidden /> Добавить диплом
          </Button>
        </div>
      </Card>
      <div className="row">
        <Button variant="primary" size="lg" loading={start.isPending} onClick={build}>
          Построить маршруты
        </Button>
        <Button variant="ghost" size="lg" disabled={start.isPending} onClick={build}>
          Пропустить
        </Button>
      </div>
      <p className="caption">
        Баллы можно добавить и позже на экране <Link to="/admission">«Поступление»</Link>.
      </p>
      <AddAchievementPanel open={adding} onClose={() => setAdding(false)} />
    </div>
  )
}
