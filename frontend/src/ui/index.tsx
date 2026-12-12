import { Check, CircleAlert, Info, LoaderCircle, TriangleAlert, X } from 'lucide-react'
import {
  type ButtonHTMLAttributes,
  type InputHTMLAttributes,
  type ReactNode,
  type SelectHTMLAttributes,
  useEffect,
  useId,
  useRef,
} from 'react'

import { errorText } from './errors'

function cx(...parts: (string | false | null | undefined)[]): string {
  return parts.filter(Boolean).join(' ')
}

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: 'primary' | 'secondary' | 'outline' | 'ghost' | 'danger'
  size?: 'sm' | 'md' | 'lg'
  loading?: boolean
  block?: boolean
}

/** One yellow primary action per panel; everything else is secondary or ghost. */
export function Button({ variant = 'secondary', size = 'md', loading = false, block = false, className, children, disabled, type = 'button', ...rest }: ButtonProps) {
  return (
    <button
      type={type}
      className={cx('btn', `btn-${variant}`, `btn-${size}`, block && 'btn-block', className)}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      {...rest}
    >
      {loading && <LoaderCircle className="spin" size={18} aria-hidden />}
      {children}
    </button>
  )
}

export function Card({ children, className, as: Tag = 'section', ...rest }: { children: ReactNode; className?: string; as?: 'section' | 'article' | 'div' | 'li' } & React.HTMLAttributes<HTMLElement>) {
  return (
    <Tag className={cx('card', className)} {...rest}>
      {children}
    </Tag>
  )
}

export type Tone = 'neutral' | 'brand' | 'success' | 'error' | 'warning' | 'info'

export function Badge({ tone = 'neutral', icon, children }: { tone?: Tone; icon?: ReactNode; children: ReactNode }) {
  return (
    <span className={cx('badge', `badge-${tone}`)}>
      {icon}
      {children}
    </span>
  )
}

const alertIcons = { info: Info, warning: TriangleAlert, error: CircleAlert } as const

export function Alert({ tone = 'info', title, children, action }: { tone?: 'info' | 'warning' | 'error'; title?: string; children?: ReactNode; action?: ReactNode }) {
  const Icon = alertIcons[tone]
  return (
    <div className={cx('alert', `alert-${tone}`)} role={tone === 'error' ? 'alert' : 'status'}>
      <Icon size={20} aria-hidden className="alert-icon" />
      <div className="alert-body">
        {title && <strong>{title}</strong>}
        {children && <div>{children}</div>}
      </div>
      {action}
    </div>
  )
}

interface FieldProps extends InputHTMLAttributes<HTMLInputElement> {
  label: string
  hint?: string
  error?: string | null
}

export function Field({ label, hint, error, id, className, ...rest }: FieldProps) {
  const generated = useId()
  const fieldId = id ?? generated
  const describedBy = error ? `${fieldId}-error` : hint ? `${fieldId}-hint` : undefined
  return (
    <div className={cx('field', className)}>
      <label htmlFor={fieldId}>{label}</label>
      <input id={fieldId} className="input" aria-invalid={error ? true : undefined} aria-describedby={describedBy} {...rest} />
      {error ? (
        <p id={`${fieldId}-error`} className="field-error">
          {error}
        </p>
      ) : (
        hint && (
          <p id={`${fieldId}-hint`} className="field-hint">
            {hint}
          </p>
        )
      )}
    </div>
  )
}

interface SelectProps extends SelectHTMLAttributes<HTMLSelectElement> {
  label: string
  children: ReactNode
}

export function Select({ label, id, children, ...rest }: SelectProps) {
  const generated = useId()
  const fieldId = id ?? generated
  return (
    <div className="field">
      <label htmlFor={fieldId}>{label}</label>
      <select id={fieldId} className="input" {...rest}>
        {children}
      </select>
    </div>
  )
}

/** A checkbox drawn as the questionnaire draws its options: a rounded box that turns yellow with a check. */
export function Checkbox({ label, ...rest }: { label: ReactNode } & InputHTMLAttributes<HTMLInputElement>) {
  return (
    <label className="check">
      <input type="checkbox" className="check-input" {...rest} />
      <span className="check-box" aria-hidden>
        <Check size={15} strokeWidth={3} />
      </span>
      <span>{label}</span>
    </label>
  )
}

interface ChoiceOption<T extends string> {
  value: T
  label: string
  hint?: string
}

/** A group of large tappable options: one choice, shown as radio buttons to assistive technology. */
export function Choice<T extends string>({
  legend,
  options,
  value,
  onChange,
  columns = 1,
  marks = false,
}: {
  legend: string
  options: ChoiceOption<T>[]
  value: T | null
  onChange: (value: T) => void
  columns?: 1 | 2 | 3 | 4
  /** Shows a radio circle in every option: rows of a questionnaire rather than tiles. */
  marks?: boolean
}) {
  const name = useId()
  return (
    <fieldset className="choice">
      <legend>{legend}</legend>
      <div className={cx('choice-grid', `choice-cols-${columns}`)}>
        {options.map((option) => (
          <label key={option.value} className={cx('choice-option', marks && 'choice-option-marked', value === option.value && 'is-selected')}>
            <input type="radio" name={name} value={option.value} checked={value === option.value} onChange={() => onChange(option.value)} />
            {marks && <span className="choice-mark" aria-hidden />}
            <span className="choice-text">
              <span className="choice-label">{option.label}</span>
              {option.hint && <span className="choice-hint">{option.hint}</span>}
            </span>
          </label>
        ))}
      </div>
    </fieldset>
  )
}

/** Two or three views of the same content, for example list and graph. */
export function Segmented<T extends string>({ label, options, value, onChange }: { label: string; options: { value: T; label: string; icon?: ReactNode }[]; value: T; onChange: (value: T) => void }) {
  return (
    <div className="segmented" role="group" aria-label={label}>
      {options.map((option) => (
        <button key={option.value} type="button" aria-pressed={value === option.value} className={cx('segmented-item', value === option.value && 'is-selected')} onClick={() => onChange(option.value)}>
          {option.icon}
          {option.label}
        </button>
      ))}
    </div>
  )
}

export function Spinner({ label = 'Загружаем' }: { label?: string }) {
  return (
    <div className="spinner" role="status">
      <LoaderCircle className="spin" size={24} aria-hidden />
      <span>{label}</span>
    </div>
  )
}

export function EmptyState({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="empty">
      <h3>{title}</h3>
      {children && <p className="muted">{children}</p>}
      {action}
    </div>
  )
}

/** What every data screen shows when a request fails: the reason and a way to repeat. */
export function LoadError({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const message = errorText(error, 'Не удалось загрузить данные. Попробуй ещё раз')
  return (
    <Alert tone="error" action={onRetry && <Button size="sm" onClick={onRetry}>Повторить</Button>}>
      {message}
    </Alert>
  )
}

/**
 * A panel over the page: a centred dialog on wide screens, a bottom sheet on phones, or a side panel.
 * Built on the native <dialog>, which traps focus and returns it on close.
 */
export function Sheet({ open, onClose, title, children, side = false }: { open: boolean; onClose: () => void; title: string; children: ReactNode; side?: boolean }) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const dialog = ref.current
    if (!dialog) return
    if (open && !dialog.open) dialog.showModal()
    if (!open && dialog.open) dialog.close()
  }, [open])
  return (
    <dialog
      ref={ref}
      className={cx('sheet', side && 'sheet-side')}
      aria-label={title}
      onClose={onClose}
      onClick={(event) => {
        // A click on the backdrop lands on the dialog element itself.
        if (event.target === ref.current) onClose()
      }}
    >
      {open && (
        <div className="sheet-content">
          <header className="sheet-header">
            <h2 className="sheet-title">{title}</h2>
            <button type="button" className="icon-btn" aria-label="Закрыть" onClick={onClose}>
              <X size={20} aria-hidden />
            </button>
          </header>
          {children}
        </div>
      )}
    </dialog>
  )
}

export function PageHeader({ title, lead, action, eyebrow }: { title: string; lead?: ReactNode; action?: ReactNode; eyebrow?: string }) {
  return (
    <header className="page-header">
      <div>
        {eyebrow && <div className="eyebrow">{eyebrow}</div>}
        <h1>{title}</h1>
        {lead && <p className="lead">{lead}</p>}
      </div>
      {action}
    </header>
  )
}

/** Shown on the screens that run on in-browser sample data until their API is merged. */
export function SampleDataNotice() {
  return (
    <p className="sample-notice">
      <Info size={16} aria-hidden />
      Здесь пока примеры данных: названия и цифры не настоящие.
    </p>
  )
}

/** A small "i" next to a heading: the hint shows on hover and on keyboard focus, and screen readers read it with the button. */
export function InfoTip({ label, children }: { label: string; children: ReactNode }) {
  const id = useId()
  return (
    <span className="infotip">
      <button type="button" className="infotip-btn" aria-label={label} aria-describedby={id}>
        <Info size={16} aria-hidden />
      </button>
      <span role="tooltip" id={id} className="infotip-text">
        {children}
      </span>
    </span>
  )
}

/** An on/off switch for a setting that applies at once. Read as a switch by assistive technology. */
export function Switch({ label, checked, disabled, onChange }: { label: string; checked: boolean; disabled?: boolean; onChange: (checked: boolean) => void }) {
  return (
    <label className="switch">
      <input type="checkbox" role="switch" aria-label={label} checked={checked} disabled={disabled} onChange={(event) => onChange(event.target.checked)} />
      <span className="switch-track" aria-hidden />
    </label>
  )
}
