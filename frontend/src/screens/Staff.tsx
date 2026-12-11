import { type FormEvent, useState } from 'react'
import { Link } from 'react-router-dom'

import { useCreateStaffEvent, useMe, useQuarantine, useStaffEventTargets } from '../api/hooks'
import type { StaffEventType } from '../api/types'
import { DomainSampleNotice, NotFound } from '../layout/Shell'
import { Alert, Button, Card, EmptyState, Field, LoadError, PageHeader, Select, Spinner } from '../ui'
import { errorText } from '../ui/errors'

function QuarantineList() {
  const quarantine = useQuarantine()
  if (quarantine.isPending) return <Spinner />
  if (quarantine.isError) return <LoadError error={quarantine.error} onRetry={() => void quarantine.refetch()} />
  if (quarantine.data.length === 0) return <EmptyState title="Карантин пуст">Все извлечения прошли автоматические проверки.</EmptyState>
  return (
    <div className="table-wrap">
      <table className="table">
        <thead>
          <tr>
            <th scope="col">Запись</th>
            <th scope="col">Что не прошло</th>
            <th scope="col">Фрагмент источника</th>
            <th scope="col">Когда</th>
          </tr>
        </thead>
        <tbody>
          {quarantine.data.map((item) => (
            <tr key={item.id}>
              <td>
                <strong>{item.opportunity_title}</strong>
                <div>
                  <a href={item.source_url} target="_blank" rel="noreferrer">
                    Источник
                  </a>
                </div>
              </td>
              <td>
                <ul className="plain-list">
                  {item.failed_checks.map((check) => (
                    <li key={check}>{check}</li>
                  ))}
                </ul>
              </td>
              <td>{item.source_excerpt ?? <span className="muted">Нет</span>}</td>
              <td>{new Date(item.created_at).toLocaleString('ru-RU', { dateStyle: 'short', timeStyle: 'short' })}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function CreateEvent() {
  const targets = useStaffEventTargets()
  const create = useCreateStaffEvent()
  const [type, setType] = useState<StaffEventType>('rule_changed')
  const [target, setTarget] = useState('')
  const [note, setNote] = useState('')
  // A rule change is about a program, a moved deadline about an opportunity.
  const fitting = (targets.data ?? []).filter((item) => item.kind === (type === 'rule_changed' ? 'program' : 'opportunity'))

  function submit(event: FormEvent) {
    event.preventDefault()
    if (!target) return
    create.mutate({ type, target_id: target, note: note.trim() })
  }

  return (
    <form className="stack" onSubmit={submit}>
      <Select
        label="Событие"
        value={type}
        onChange={(event) => {
          setType(event.target.value as StaffEventType)
          setTarget('')
          create.reset()
        }}
      >
        <option value="rule_changed">Вуз изменил правила приёма</option>
        <option value="deadline_moved">Сдвинулся дедлайн</option>
      </Select>
      {targets.isError && <LoadError error={targets.error} onRetry={() => void targets.refetch()} />}
      <Select label="Что затронуто" value={target} onChange={(event) => setTarget(event.target.value)} required>
        <option value="">Выбери из принятого маршрута</option>
        {fitting.map((item) => (
          <option key={item.id} value={item.id}>
            {item.title}
          </option>
        ))}
      </Select>
      {targets.isSuccess && fitting.length === 0 && <p className="caption">У этой учётной записи нет принятого маршрута с подходящими записями.</p>}
      <Field label="Пояснение" value={note} onChange={(event) => setNote(event.target.value)} maxLength={300} hint="Попадёт в описание причины перестройки" />
      {create.isError && <Alert tone="error">{errorText(create.error)}</Alert>}
      {create.isSuccess && (
        <Alert title="Событие создано" action={<Link to="/replan" className="btn btn-sm">Открыть</Link>}>
          Предложение появится на экране перестройки.
        </Alert>
      )}
      <Button type="submit" variant="primary" loading={create.isPending} disabled={!target}>
        Создать событие
      </Button>
    </form>
  )
}

/** Opened by URL only and only for staff. Everyone else sees the ordinary "no such page". */
export function Staff() {
  const me = useMe()
  if (!me.data?.is_staff) return <NotFound />
  return (
    <div className="stack-lg">
      <PageHeader title="Служебное" lead="Записи каталога, которые не прошли автоматическую проверку, и события для демонстрации перестройки." />
      <DomainSampleNotice />
      <div className="two-cols">
        <Card className="stack">
          <h3>Карантин</h3>
          <QuarantineList />
        </Card>
        <Card className="stack">
          <h3>Создать событие</h3>
          <CreateEvent />
        </Card>
      </div>
    </div>
  )
}
