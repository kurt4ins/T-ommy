import { type FormEvent, useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'

import { useAuthActions } from '../api/hooks'
import { readDraft } from '../features/onboarding/draft'
import { Wizard } from '../layout/Shell'
import { Alert, Button, Checkbox, Field } from '../ui'
import { errorText } from '../ui/errors'

export function Register() {
  const navigate = useNavigate()
  const { register } = useAuthActions()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [age, setAge] = useState(false)
  const [consent, setConsent] = useState(false)
  const draft = readDraft()

  async function submit(event: FormEvent) {
    event.preventDefault()
    try {
      await register.mutateAsync({ email, password, age_confirmed: age, consent })
    } catch {
      return // shown from the mutation state
    }
    // The two answers wait in the browser; the conditions screen asks the rest and saves the profile.
    navigate(draft ? '/conditions' : '/')
  }

  const passwordError = password.length > 0 && password.length < 8 ? 'Пароль должен быть не короче 8 символов' : null
  return (
    <Wizard aside={<Link to="/login">Войти</Link>}>
      <form className="stack-lg" onSubmit={(event) => void submit(event)}>
        <div>
          <h2>Регистрация</h2>
          <p className="lead">{draft ? 'Нужны только почта и пароль. Ответы сохраним, а потом спросим регион, время и бюджет.' : 'Нужны только почта и пароль.'}</p>
        </div>
        <div className="stack">
          <Field label="Почта" type="email" required autoComplete="email" value={email} onChange={(event) => setEmail(event.target.value)} />
          <Field
            label="Пароль"
            type="password"
            required
            minLength={8}
            maxLength={128}
            autoComplete="new-password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            hint="Не короче 8 символов"
            error={passwordError}
          />
          <div>
            <Checkbox label="Мне уже есть 14 лет" checked={age} onChange={(event) => setAge(event.target.checked)} />
            <Checkbox label="Согласен на обработку данных: почта и ответы о подготовке. Фамилию, школу и документы мы не спрашиваем" checked={consent} onChange={(event) => setConsent(event.target.checked)} />
          </div>
        </div>
        {register.isError && <Alert tone="error">{errorText(register.error)}</Alert>}
        <Button type="submit" variant="primary" size="lg" block loading={register.isPending} disabled={!age || !consent || !email || password.length < 8}>
          Зарегистрироваться
        </Button>
      </form>
    </Wizard>
  )
}

export function Login() {
  const navigate = useNavigate()
  const location = useLocation()
  const { login } = useAuthActions()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const from = (location.state as { from?: string } | null)?.from ?? '/'

  async function submit(event: FormEvent) {
    event.preventDefault()
    try {
      await login.mutateAsync({ email, password })
      navigate(from, { replace: true })
    } catch {
      // shown from the mutation state
    }
  }

  return (
    <Wizard aside={<Link to="/start">Я здесь впервые</Link>}>
      <form className="stack-lg" onSubmit={(event) => void submit(event)}>
        <h2>Вход</h2>
        <div className="stack">
          <Field label="Почта" type="email" required autoComplete="email" value={email} onChange={(event) => setEmail(event.target.value)} />
          <Field label="Пароль" type="password" required autoComplete="current-password" value={password} onChange={(event) => setPassword(event.target.value)} />
        </div>
        {login.isError && <Alert tone="error">{errorText(login.error)}</Alert>}
        <Button type="submit" variant="primary" size="lg" block loading={login.isPending} disabled={!email || !password}>
          Войти
        </Button>
      </form>
    </Wizard>
  )
}
