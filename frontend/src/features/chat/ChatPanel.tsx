import { Send } from 'lucide-react'
import { type FormEvent, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'

import { useChat, useSendChatMessage } from '../../api/hooks'
import { backend } from '../../api/index'
import { isAgentNotNow } from '../../domain/agent'
import { stageLabels } from '../../domain/labels'
import { Alert, Button, LoadError, SampleDataNotice, Sheet, Spinner } from '../../ui'
import { errorText } from '../../ui/errors'

const prompts = ['Почему маршрут такой?', 'У меня новость', 'Хочу изменить план']

/**
 * Side panel next to the route: ask "why", tell news, ask for a change.
 * While the agent works the panel names the stage it is at, not raw reasoning.
 * The panel never changes the plan itself: a change arrives as a proposal to confirm.
 */
export function ChatPanel({ open, onClose }: { open: boolean; onClose: () => void }) {
  const chat = useChat(open)
  const send = useSendChatMessage()
  const [text, setText] = useState('')
  const logEnd = useRef<HTMLDivElement>(null)
  const busy = Boolean(chat.data?.active_run) || send.isPending
  const count = chat.data?.messages.length ?? 0

  useEffect(() => {
    logEnd.current?.scrollIntoView?.({ block: 'end' })
  }, [count, busy])

  function submit(event: FormEvent) {
    event.preventDefault()
    const content = text.trim()
    if (!content || busy) return
    send.mutate(content, { onSuccess: () => setText('') })
  }

  return (
    <Sheet open={open} onClose={onClose} title="Спросить о маршруте" side>
      <div className="chat">
        {backend.mocked.domain && <SampleDataNotice />}
        <div className="chat-log" aria-live="polite">
          {chat.isPending && <Spinner />}
          {chat.isError && <LoadError error={chat.error} onRetry={() => void chat.refetch()} />}
          {chat.data && count === 0 && <p className="muted">Спроси, почему маршрут такой, расскажи о новом результате или попроси что-то поменять. На посторонние темы помощник не отвечает.</p>}
          {chat.data?.messages.map((message) => (
            <div key={message.id} className={`chat-message${message.role === 'user' ? ' is-user' : ''}`}>
              <span className="sr-only">{message.role === 'user' ? 'Ты: ' : 'Помощник: '}</span>
              <span className="pre-line">{message.content}</span>
              {message.proposal_version_id && (
                <div>
                  <Link to="/replan" onClick={onClose}>
                    Посмотреть предложение
                  </Link>
                </div>
              )}
            </div>
          ))}
          {chat.data?.active_run && (
            // Which stages a chat run takes depends on the message, so only the current one is named.
            <div className="chat-message">
              <Spinner label={chat.data.active_run.current_stage ? stageLabels[chat.data.active_run.current_stage] : 'Готовим ответ'} />
            </div>
          )}
          <div ref={logEnd} />
        </div>
        {send.isError && <Alert tone={isAgentNotNow(send.error) ? 'info' : 'error'}>{errorText(send.error)}</Alert>}
        <div className="chips">
          {prompts.map((prompt) => (
            <button key={prompt} type="button" className="chip" onClick={() => setText(prompt)}>
              {prompt}
            </button>
          ))}
        </div>
        <form className="chat-form" onSubmit={submit}>
          <label className="sr-only" htmlFor="chat-input">
            Сообщение
          </label>
          <input id="chat-input" className="input" value={text} onChange={(event) => setText(event.target.value)} placeholder="Напиши сообщение" maxLength={2000} autoComplete="off" />
          <Button type="submit" variant="primary" disabled={!text.trim() || busy} aria-label="Отправить">
            <Send size={18} aria-hidden />
          </Button>
        </form>
        <p className="caption">Маршрут меняется только после твоего подтверждения.</p>
      </div>
    </Sheet>
  )
}
