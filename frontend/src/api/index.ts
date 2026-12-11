import { type Backend, BackendError, type DomainApi } from './backend'
import { createMockBackend } from './mock/backend'
import { realAccounts, realDomain } from './real'

function notConnected(): never {
  throw new BackendError(503, 'not_connected', 'Эта часть сервиса ещё не подключена')
}

/**
 * `VITE_API_MODE=mock` runs the whole app in the browser on sample data (no backend needed).
 *
 * By default everything the backend serves goes to the real API. What is left:
 * - the chat panel answers with a sample until the agent's API is merged (the panel says so);
 * - nothing builds strategies in the background yet: routes are built by the planning code at once;
 * - goals suggested by reactions and manual events are reported as not connected (`pending`):
 *   samples of them next to a real plan would only mislead.
 */
function createBackend(): Backend {
  const mock = createMockBackend(window.localStorage)
  if (import.meta.env.VITE_API_MODE === 'mock') {
    return {
      accounts: mock.accounts,
      domain: mock.domain,
      mocked: { accounts: true, domain: true, chat: true },
      pending: { goalSuggestions: false, staffEvents: false },
    }
  }
  const domain: DomainApi = {
    ...realDomain,
    getBuildRun: async () => null,
    getChat: mock.domain.getChat,
    sendChatMessage: mock.domain.sendChatMessage,
    getStaffEventTargets: async () => [],
    createStaffEvent: async () => notConnected(),
  }
  return {
    accounts: realAccounts,
    domain,
    mocked: { accounts: false, domain: false, chat: true },
    pending: { goalSuggestions: true, staffEvents: true },
  }
}

export const backend: Backend = createBackend()
