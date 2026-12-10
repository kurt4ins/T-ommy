import createClient from 'openapi-fetch'

import type { paths } from './schema'

/**
 * Typed client for the backend API.
 *
 * Paths, request bodies and responses come from `schema.d.ts`, which is generated
 * from docs/api/openapi.json with `npm run gen:api`. Do not edit it by hand.
 * The session lives in an HttpOnly cookie, so requests always send credentials.
 */
export const api = createClient<paths>({ baseUrl: '/', credentials: 'include' })

/** Body of every business error the API returns. `detail` is ready to show to the person. */
export interface ApiError {
  status_code: number
  /** Stable reason, for example `email_taken`. */
  code: string
  detail: string
}

export function isApiError(value: unknown): value is ApiError {
  return (
    typeof value === 'object' &&
    value !== null &&
    typeof (value as ApiError).code === 'string' &&
    typeof (value as ApiError).detail === 'string'
  )
}
