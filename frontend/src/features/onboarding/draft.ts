import type { ProfileInput } from '../../api/types'

export type Intent = 'university' | 'internship' | 'unknown'

export interface OnboardingDraft {
  profile: ProfileInput
  intent: Intent
}

const DRAFT_KEY = 'tnav-onboarding'
const INTENT_KEY = 'tnav-intent'

/**
 * Onboarding happens before registration, so its answers wait in the browser
 * and are sent to the profile right after the account appears.
 */
export function saveDraft(draft: OnboardingDraft): void {
  window.sessionStorage.setItem(DRAFT_KEY, JSON.stringify(draft))
  window.localStorage.setItem(INTENT_KEY, draft.intent)
}

export function readDraft(): OnboardingDraft | null {
  const raw = window.sessionStorage.getItem(DRAFT_KEY)
  if (!raw) return null
  try {
    return JSON.parse(raw) as OnboardingDraft
  } catch {
    return null
  }
}

export function clearDraft(): void {
  window.sessionStorage.removeItem(DRAFT_KEY)
}

/** "I don't know yet" leads to the feed instead of the goal form. Not part of the profile table, so kept locally. */
export function readIntent(): Intent | null {
  const value = window.localStorage.getItem(INTENT_KEY)
  return value === 'university' || value === 'internship' || value === 'unknown' ? value : null
}
