import { availableIntents, INTENTS, type Intent, parseStudy, type Study, studyValue } from '../../domain/onboarding'

export type { Intent } from '../../domain/onboarding'

/**
 * The two answers given before registration. The rest of the profile (region, hours, money)
 * is asked right after the account appears, on the conditions screen.
 */
export interface OnboardingDraft extends Study {
  intent: Intent
}

const DRAFT_KEY = 'tnav-onboarding-v2'
const INTENT_KEY = 'tnav-intent'

function isIntent(value: unknown): value is Intent {
  return (INTENTS as readonly unknown[]).includes(value)
}

/** Onboarding happens before registration, so its answers wait in the browser until the profile is saved. */
export function saveDraft(draft: OnboardingDraft): void {
  window.localStorage.setItem(DRAFT_KEY, JSON.stringify(draft))
  window.localStorage.setItem(INTENT_KEY, draft.intent)
}

export function readDraft(): OnboardingDraft | null {
  const raw = window.localStorage.getItem(DRAFT_KEY)
  if (!raw) return null
  try {
    const value = JSON.parse(raw) as Partial<OnboardingDraft>
    const study = parseStudy(studyValue({ track: value.track!, grade: Number(value.grade) }))
    // A goal that is no longer offered for this study (an older draft) means the questions are asked again.
    return study && isIntent(value.intent) && availableIntents(study).includes(value.intent) ? { ...study, intent: value.intent } : null
  } catch {
    return null
  }
}

export function clearDraft(): void {
  window.localStorage.removeItem(DRAFT_KEY)
}

/** The goal picked in the questionnaire decides what the goal screen opens with. Not part of the profile table, so kept locally. */
export function readIntent(): Intent | null {
  const value = window.localStorage.getItem(INTENT_KEY)
  return isIntent(value) ? value : null
}
