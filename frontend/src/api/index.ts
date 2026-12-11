import { type Backend, BackendError, type DomainApi } from './backend'
import { createMockBackend } from './mock/backend'
import { realAccounts, realDomain } from './real'

function notConnected(): never {
  throw new BackendError(503, 'not_connected', 'Эта часть сервиса ещё не подключена')
}

/**
 * `VITE_API_MODE=mock` runs the whole app in the browser on sample data (no backend needed).
 *
 * By default everything goes to the real API. What is left: manual events for the staff are reported
 * as not connected (`pending`), because the backend does not serve them yet.
 */
function createBackend(): Backend {
  const mock = createMockBackend(window.localStorage)
  if (import.meta.env.VITE_API_MODE === 'mock') {
    return { accounts: mock.accounts, domain: mock.domain, mocked: { accounts: true, domain: true }, pending: { staffEvents: false } }
  }
  const domain: DomainApi = {
    ...realDomain,
    getStaffEventTargets: async () => [],
    createStaffEvent: async () => notConnected(),
  }
  return { accounts: realAccounts, domain, mocked: { accounts: false, domain: false }, pending: { staffEvents: true } }
}

export const backend: Backend = createBackend()
