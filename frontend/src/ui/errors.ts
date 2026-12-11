import { BackendError } from '../api/backend'

/** Text of a failed request for the person: the API's own words when it gave them, a plain fallback otherwise. */
export function errorText(error: unknown, fallback = 'Не удалось выполнить запрос. Попробуй ещё раз'): string {
  return error instanceof BackendError ? error.message : fallback
}
