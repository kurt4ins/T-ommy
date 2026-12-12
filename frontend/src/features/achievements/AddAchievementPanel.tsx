import { Plus } from 'lucide-react'
import { type FormEvent, useState } from 'react'

import { useAchievementActions, useAchievementOptions, useAchievements } from '../../api/hooks'
import type { AchievementResult, Opportunity } from '../../api/types'
import { kindLabels, resultLabels } from '../../domain/labels'
import { Alert, Badge, Button, Choice, Field, LoadError, Sheet, Spinner } from '../../ui'
import { errorText } from '../../ui/errors'

/** Search the catalog for an olympiad or a course the person took part in, or type it in one line. */
export function AddAchievementPanel({ open, onClose }: { open: boolean; onClose: () => void }) {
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
