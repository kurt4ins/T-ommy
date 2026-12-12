import { ArrowDown, ArrowUp, X } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'

import { useCreateGoal, useFit, useGoal, useInternships, useOrganizations, useProfile, usePrograms } from '../api/hooks'
import type { Program } from '../api/types'
import { formatDate } from '../domain/format'
import { MAX_PROGRAMS_PER_UNIVERSITY, MAX_UNIVERSITIES, type Selection, moveProgram, passingScoreText, toggleProgram } from '../domain/goal'
import { availableIntents, goalIntent, type Intent } from '../domain/onboarding'
import { readIntent } from '../features/onboarding/draft'
import { DomainSampleNotice } from '../layout/Shell'
import { Alert, Button, Card, Checkbox, Choice, EmptyState, LoadError, PageHeader, Segmented, Spinner } from '../ui'
import { errorText } from '../ui/errors'

type GoalKind = Exclude<Intent, 'college'>

function ProgramPicker({ organizationId, selection, paid, onToggle }: { organizationId: string; selection: Selection; paid: boolean; onToggle: (program: Program) => void }) {
  const programs = usePrograms(organizationId)
  if (programs.isPending) return <Spinner />
  if (programs.isError) return <LoadError error={programs.error} onRetry={() => void programs.refetch()} />
  if (programs.data.length === 0) return <p className="muted">В каталоге пока нет программ этого вуза.</p>
  return (
    <ul className="option-list">
      {programs.data.map((program) => (
        <li key={program.id} className="option">
          <Checkbox
            checked={selection.some((item) => item.id === program.id)}
            onChange={() => onToggle(program)}
            label={
              <>
                <span className="option-title">{program.name}</span>
                <span className="caption" style={{ display: 'block' }}>
                  {passingScoreText(program, 'budget')}
                  {paid && <>. {passingScoreText(program, 'paid')}</>}
                </span>
              </>
            }
          />
        </li>
      ))}
    </ul>
  )
}

function UniversityGoal({ paid }: { paid: boolean }) {
  const navigate = useNavigate()
  const organizations = useOrganizations()
  const createGoal = useCreateGoal({ build: false })
  const [open, setOpen] = useState<string | null>(null)
  const [selection, setSelection] = useState<Selection>([])
  const [limit, setLimit] = useState<string | null>(null)

  if (organizations.isPending) return <Spinner />
  if (organizations.isError) return <LoadError error={organizations.error} onRetry={() => void organizations.refetch()} />

  const chosenUniversities = new Set(selection.map((program) => program.organization_id))
  function toggle(program: Program) {
    const result = toggleProgram(selection, program)
    if (result.ok) {
      setSelection(result.selection)
      setLimit(null)
    } else {
      setLimit(result.reason)
    }
  }

  return (
    <div className="two-cols">
      <Card className="stack">
        <div>
          <h3>Вузы и программы</h3>
          <p className="caption">
            До {MAX_UNIVERSITIES} вузов, до {MAX_PROGRAMS_PER_UNIVERSITY} программ в каждом. Проходной балл показан за прошлый год: условия нового года могут отличаться.
          </p>
        </div>
        <div className="chips">
          {organizations.data.map((organization) => (
            <button key={organization.id} type="button" className="chip" aria-pressed={open === organization.id} onClick={() => setOpen(open === organization.id ? null : organization.id)}>
              {organization.name}
              {chosenUniversities.has(organization.id) && <span className="sr-only"> (выбран)</span>}
              {chosenUniversities.has(organization.id) && <span aria-hidden>&nbsp;· {selection.filter((program) => program.organization_id === organization.id).length}</span>}
            </button>
          ))}
        </div>
        {limit && <Alert tone="warning">{limit}</Alert>}
        {open ? <ProgramPicker organizationId={open} selection={selection} paid={paid} onToggle={toggle} /> : <p className="muted">Выбери вуз, чтобы увидеть программы.</p>}
      </Card>
      <Card className="stack">
        <div>
          <h3>Твой порядок</h3>
          <p className="caption">Сверху то, куда хочется больше всего. Порядок влияет на приоритет шагов.</p>
        </div>
        {selection.length === 0 && <p className="muted">Пока ничего не выбрано.</p>}
        <ol className="option-list">
          {selection.map((program, index) => (
            <li key={program.id} className="option">
              <strong aria-hidden>{index + 1}</strong>
              <div className="grow">
                <div className="option-title">{program.name}</div>
                <div className="caption">{program.organization_name}</div>
              </div>
              <button type="button" className="icon-btn" aria-label={`Выше: ${program.name}, ${program.organization_name}`} disabled={index === 0} onClick={() => setSelection(moveProgram(selection, index, -1))}>
                <ArrowUp size={18} aria-hidden />
              </button>
              <button type="button" className="icon-btn" aria-label={`Ниже: ${program.name}, ${program.organization_name}`} disabled={index === selection.length - 1} onClick={() => setSelection(moveProgram(selection, index, 1))}>
                <ArrowDown size={18} aria-hidden />
              </button>
              <button type="button" className="icon-btn" aria-label={`Убрать: ${program.name}, ${program.organization_name}`} onClick={() => toggle(program)}>
                <X size={18} aria-hidden />
              </button>
            </li>
          ))}
        </ol>
        {createGoal.isError && <Alert tone="error">{errorText(createGoal.error)}</Alert>}
        <Button
          variant="primary"
          size="lg"
          disabled={selection.length === 0}
          loading={createGoal.isPending}
          onClick={() =>
            createGoal.mutate(
              { type: 'university', title: 'Поступить в вуз на ИТ-направление', program_ids: selection.map((program) => program.id), opportunity_id: null },
              // Scores and diplomas first: they make the forecast exact, and a final score takes a subject off the route.
              { onSuccess: () => navigate('/goal/details') },
            )
          }
        >
          Построить маршруты
        </Button>
      </Card>
    </div>
  )
}

function InternshipGoal() {
  const navigate = useNavigate()
  const internships = useInternships()
  const fit = useFit((internships.data ?? []).map((item) => item.id))
  const createGoal = useCreateGoal()
  const [chosen, setChosen] = useState<string | null>(null)

  if (internships.isPending) return <Spinner />
  if (internships.isError) return <LoadError error={internships.error} onRetry={() => void internships.refetch()} />
  if (internships.data.length === 0) return <EmptyState title="В каталоге пока нет стажировок">Загляни позже: каталог обновляется сам.</EmptyState>
  const problems = (id: string) => fit.data?.[id] ?? []
  // What the person can go for comes first; the rest stays in the list, each with what stands in the way.
  const ordered = [...internships.data].sort((one, other) => Number(problems(one.id).length > 0) - Number(problems(other.id).length > 0))
  const selected = internships.data.find((item) => item.id === chosen)
  const blocked = selected ? problems(selected.id) : []

  return (
    <Card className="stack">
      <Choice
        legend="Стажировка"
        value={chosen}
        onChange={setChosen}
        options={ordered.map((item) => ({
          value: item.id,
          label: `${item.organization_name}: ${item.title}`,
          hint:
            problems(item.id).length > 0
              ? `Пока не подходит: ${problems(item.id).join('; ')}`
              : item.deadline_on
                ? `Заявки до ${formatDate(item.deadline_on)}`
                : 'Срок подачи заявок неизвестен',
        }))}
      />
      {blocked.length > 0 && (
        <Alert
          tone="warning"
          title="Маршрут к этой стажировке сейчас не построить"
          action={
            <Link to="/conditions" state={{ returnTo: '/goal' }} className="btn btn-sm">
              Изменить ответы
            </Link>
          }
        >
          {blocked.map((problem) => problem.charAt(0).toUpperCase() + problem.slice(1)).join('. ')}. Если ответ в анкете устарел или ты готов к переезду, поменяй его, и маршрут построится. Или выбери стажировку выше.
        </Alert>
      )}
      {createGoal.isError && <Alert tone="error">{errorText(createGoal.error)}</Alert>}
      <Button
        variant={blocked.length > 0 ? 'secondary' : 'primary'}
        size="lg"
        disabled={!selected}
        loading={createGoal.isPending}
        onClick={() =>
          selected &&
          createGoal.mutate(
            { type: 'internship', title: `Стажировка: ${selected.organization_name}`, program_ids: [], opportunity_id: selected.id },
            { onSuccess: () => navigate('/strategies') },
          )
        }
      >
        {blocked.length > 0 ? 'Всё равно выбрать цель' : 'Построить маршруты'}
      </Button>
    </Card>
  )
}

const goalLeads = {
  university: 'Выбери программы, на которые хочешь поступить. Маршруты построим сразу под все.',
  internship: 'Выбери стажировку, к которой будем готовиться.',
}

/** One goal: up to 4 universities with up to 4 programs each, or one internship. */
export function GoalSetup() {
  const profile = useProfile()
  const goal = useGoal()
  const [picked, setPicked] = useState<GoalKind | null>(null)
  if (profile.isPending || goal.isPending) return <Spinner />
  if (profile.isError) return <LoadError error={profile.error} onRetry={() => void profile.refetch()} />
  const study = profile.data ? { track: profile.data.track, grade: profile.data.grade } : null
  // Both goals are offered where the questionnaire offers both; it opens on the one picked there.
  const offered = (study ? availableIntents(study) : (['university'] as Intent[])).filter((intent): intent is GoalKind => intent !== 'college')
  const asked = readIntent()
  const fallback = asked && asked !== 'college' && offered.includes(asked) ? asked : offered.includes(goalIntent(study?.track ?? 'school')) ? goalIntent(study?.track ?? 'school') : offered[0]!
  const kind = picked && offered.includes(picked) ? picked : fallback
  return (
    <div className="stack-lg">
      <PageHeader title="Цель" lead={goalLeads[kind]} />
      <DomainSampleNotice />
      {goal.data && (
        <Alert tone="warning" title={`Сейчас цель: ${goal.data.title}`}>
          Активная цель одна. Новая заменит её, а выполненные шаги останутся в достижениях.
        </Alert>
      )}
      {offered.length > 1 && (
        <Segmented
          label="Какая цель"
          value={kind}
          onChange={setPicked}
          options={offered.map((value) => ({ value, label: value === 'university' ? 'Поступить в вуз' : 'Попасть на стажировку' }))}
        />
      )}
      {!goal.data && (
        <p className="muted">
          Пока не знаешь, чего хочешь? Отмечай интересное <Link to="/feed">в ленте возможностей</Link>: по отметкам подберём цели или соберём маршрут из лёгких шагов.
        </p>
      )}
      {kind === 'university' ? <UniversityGoal paid={profile.data?.paid_tuition ?? false} /> : <InternshipGoal />}
    </div>
  )
}
