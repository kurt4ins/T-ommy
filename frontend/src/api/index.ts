import type { Backend } from './backend'
import { createMockBackend } from './mock/backend'
import { realAccounts, realDomain } from './real'

/**
 * `VITE_API_MODE=mock` runs the whole app in the browser on sample data (no backend needed).
 * By default everything goes to the real API.
 */
function createBackend(): Backend {
  if (import.meta.env.VITE_API_MODE === 'mock') {
    const mock = createMockBackend(window.localStorage)
    return { accounts: mock.accounts, domain: mock.domain, mocked: { accounts: true, domain: true } }
  }
  return { accounts: realAccounts, domain: realDomain, mocked: { accounts: false, domain: false } }
}

export const backend: Backend = createBackend()
