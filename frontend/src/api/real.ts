import { type AccountsApi, BackendError } from './backend'
import { api, isApiError } from './client'

function fail(error: unknown, status: number): never {
  if (isApiError(error)) throw new BackendError(error.status_code, error.code, error.detail)
  throw new BackendError(status, 'unknown', 'Не удалось выполнить запрос. Попробуй ещё раз')
}

export const realAccounts: AccountsApi = {
  async me() {
    const { data, error, response } = await api.GET('/api/accounts/me')
    if (response.status === 401) return null
    if (!data) fail(error, response.status)
    return data
  },
  async register(body) {
    const { data, error, response } = await api.POST('/api/accounts/register', { body })
    if (!data) fail(error, response.status)
    return data
  },
  async login(body) {
    const { data, error, response } = await api.POST('/api/accounts/login', { body })
    if (!data) fail(error, response.status)
    return data
  },
  async logout() {
    const { error, response } = await api.POST('/api/accounts/logout')
    if (!response.ok) fail(error, response.status)
  },
  async createTelegramLinkCode() {
    const { data, error, response } = await api.POST('/api/accounts/telegram/link-code')
    if (!data) fail(error, response.status)
    return data
  },
  async unlinkTelegram() {
    const { error, response } = await api.DELETE('/api/accounts/telegram')
    if (!response.ok) fail(error, response.status)
  },
}
