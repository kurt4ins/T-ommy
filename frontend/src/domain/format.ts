const MONTHS = ['января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря']

/** Russian plural: plural(3, 'час', 'часа', 'часов') -> 'часа'. */
export function plural(count: number, one: string, few: string, many: string): string {
  const n = Math.abs(count) % 100
  const last = n % 10
  if (n > 10 && n < 20) return many
  if (last === 1) return one
  if (last >= 2 && last <= 4) return few
  return many
}

/** "2027-03-05" -> "5 марта 2027". Dates are calendar days: no time zone shifts. */
export function formatDate(iso: string, withYear = true): string {
  const [year, month, day] = iso.slice(0, 10).split('-').map(Number)
  const name = MONTHS[(month ?? 1) - 1] ?? ''
  return withYear ? `${day} ${name} ${year}` : `${day} ${name}`
}

export function formatHours(hours: number): string {
  return `${hours} ${plural(hours, 'час', 'часа', 'часов')}`
}

export function formatMoney(amount: number): string {
  if (amount === 0) return 'Бесплатно'
  return `${amount.toLocaleString('ru-RU').replace(/ | /g, ' ')} ₽`
}

export function formatShare(share: number): string {
  return `${Math.round(share * 100)}%`
}

/** Whole days from `today` to `iso`; negative when the date has passed. */
export function daysUntil(iso: string, today: string): number {
  const ms = Date.parse(`${iso.slice(0, 10)}T00:00:00Z`) - Date.parse(`${today.slice(0, 10)}T00:00:00Z`)
  return Math.round(ms / 86_400_000)
}

export function todayIso(now: Date = new Date()): string {
  const month = String(now.getMonth() + 1).padStart(2, '0')
  const day = String(now.getDate()).padStart(2, '0')
  return `${now.getFullYear()}-${month}-${day}`
}
