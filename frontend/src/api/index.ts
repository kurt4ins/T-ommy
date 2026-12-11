import type { Backend } from './backend'
import { createMockBackend } from './mock/backend'
import { realAccounts } from './real'

/**
 * `VITE_API_MODE=mock` runs the whole app in the browser on sample data (no backend needed).
 * By default accounts go to the real API and the rest is mocked until its endpoints are merged.
 */
function createBackend(): Backend {
  const mock = createMockBackend(window.localStorage)
  if (import.meta.env.VITE_API_MODE === 'mock') {
    return { accounts: mock.accounts, domain: mock.domain, mocked: { accounts: true, domain: true } }
  }
  return { accounts: realAccounts, domain: mock.domain, mocked: { accounts: false, domain: true } }
}

export const backend: Backend = createBackend()
