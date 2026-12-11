import { CalendarDays, Check, Copy, RefreshCw, X } from 'lucide-react'
import { useEffect, useId, useRef, useState } from 'react'

import { useCalendarUrl, useRotateCalendarUrl } from '../../api/hooks'
import { Alert, Button, LoadError, Spinner } from '../../ui'
import { errorText } from '../../ui/errors'
import { googleCalendarUrl, type SubscriptionState, useCalendarMark, webcalUrl } from './subscription'

const LABELS: Record<SubscriptionState, string> = {
  new: 'Календарь: подпишись на дедлайны',
  seen: 'Календарь: не подключён',
  connected: 'Календарь: подключён',
}

/** How to add the link to a calendar app and the mark that it is added. In the top bar it pops up; in the profile it stands inline. */
export function CalendarPanel({ id, state, onMark, onClose, inline = false }: { id?: string; state: SubscriptionState; onMark: (state: 'seen' | 'connected') => void; onClose?: () => void; inline?: boolean }) {
  const calendar = useCalendarUrl()
  const rotate = useRotateCalendarUrl()
  const [copied, setCopied] = useState<boolean | null>(null)
  const url = calendar.data
  return (
    <div className={inline ? 'cal-inline' : 'cal-pop'} role={inline ? undefined : 'dialog'} aria-labelledby={inline ? undefined : `${id}-title`} id={id}>
      {!inline && (
        <div className="row-between">
          <h3 id={`${id}-title`}>Дедлайны в твоём календаре</h3>
          <button type="button" className="icon-btn icon-btn-sm" aria-label="Закрыть" onClick={onClose}>
            <X size={16} aria-hidden />
          </button>
        </div>
      )}
      <p className="muted">Подпишись один раз, и шаги маршрута с дедлайнами появятся в твоём календаре. Он обновляется сам, с задержкой до суток.</p>
      {calendar.isPending && <Spinner />}
      {calendar.isError && <LoadError error={calendar.error} onRetry={() => void calendar.refetch()} />}
      {url && (
        <>
          <div className="cal-pop-actions">
            <a className="btn btn-primary btn-sm" href={webcalUrl(url)}>
              Apple или Outlook
            </a>
            <a className="btn btn-outline btn-sm" href={googleCalendarUrl(url)} target="_blank" rel="noreferrer">
              Google Календарь
            </a>
            <Button
              size="sm"
              variant="outline"
              onClick={() =>
                navigator.clipboard.writeText(url).then(
                  () => setCopied(true),
                  () => setCopied(false),
                )
              }
            >
              <Copy size={16} aria-hidden /> Ссылка
            </Button>
          </div>
          <span role="status" className="caption">
            {copied === true && 'Ссылка скопирована'}
            {copied === false && <span className="code">{url}</span>}
          </span>
          <div className="cal-pop-mark">
            {state === 'connected' ? (
              <>
                <span className="row cal-pop-on">
                  <Check size={16} aria-hidden /> Подключён
                </span>
                <button type="button" className="textbtn" onClick={() => onMark('seen')}>
                  Я отписался
                </button>
              </>
            ) : (
              <Button size="sm" onClick={() => onMark('connected')}>
                <Check size={16} aria-hidden /> Я добавил календарь
              </Button>
            )}
          </div>
          <div className="cal-pop-foot">
            <small className="muted">Ссылка секретная: по ней виден твой план.</small>
            <button
              type="button"
              className="textbtn"
              disabled={rotate.isPending}
              onClick={() => {
                setCopied(null)
                rotate.mutate(undefined, { onSuccess: () => onMark('seen') })
              }}
            >
              <RefreshCw size={14} aria-hidden /> Новая ссылка
            </button>
          </div>
          {rotate.isSuccess && <small className="caption">Прежняя ссылка больше не работает: добавь в календарь новую.</small>}
          {rotate.isError && <Alert tone="error">{errorText(rotate.error)}</Alert>}
        </>
      )}
    </div>
  )
}

/**
 * The calendar subscription in the top bar: yellow with a check when the person added it, a small "!"
 * until they first open it, plain white otherwise. The panel gives the link for calendar apps.
 */
export function CalendarButton({ userId }: { userId: string }) {
  const [state, mark] = useCalendarMark(userId)
  const [open, setOpen] = useState(false)
  const root = useRef<HTMLDivElement>(null)
  const id = useId()

  useEffect(() => {
    if (!open) return
    const onDown = (event: MouseEvent) => {
      if (root.current && !root.current.contains(event.target as Node)) setOpen(false)
    }
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpen(false)
    }
    document.addEventListener('mousedown', onDown)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', onDown)
      document.removeEventListener('keydown', onKey)
    }
  }, [open])

  return (
    <div className="cal-wrap" ref={root}>
      <button
        type="button"
        className={`icon-btn cal-btn${state === 'connected' ? ' is-on' : ''}`}
        aria-label={LABELS[state]}
        aria-expanded={open}
        aria-controls={open ? id : undefined}
        onClick={() => {
          if (state === 'new') mark('seen')
          setOpen(!open)
        }}
      >
        <CalendarDays size={20} aria-hidden />
        {state === 'connected' && (
          <i className="cal-badge cal-badge-on" aria-hidden>
            <Check size={10} strokeWidth={3.5} />
          </i>
        )}
        {state === 'new' && (
          <i className="cal-badge cal-badge-new" aria-hidden>
            !
          </i>
        )}
      </button>
      {open && <CalendarPanel id={id} state={state} onMark={mark} onClose={() => setOpen(false)} />}
    </div>
  )
}
