import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef } from 'react'

import { isActive } from '../domain/agent'

import type { Registration } from './backend'
import { backend } from './index'
import type {
  NewAchievement,
  NewExamScore,
  NewGoal,
  NotificationSettings,
  PreviewRequest,
  ProfileInput,
  Reaction,
  SkippedStrategy,
  StaffEvent,
  StepProgress,
  User,
  WhatIfRequest,
} from './types'

const { accounts, domain } = backend

export const keys = {
  me: ['me'] as const,
  profile: ['profile'] as const,
  achievements: ['achievements'] as const,
  examScores: ['exam-scores'] as const,
  admission: ['admission'] as const,
  skipped: ['skipped-strategies'] as const,
  buildStart: ['build-start-error'] as const,
  telegramBot: ['telegram-bot'] as const,
  achievementOptions: (text: string) => ['achievement-options', text] as const,
  organizations: ['organizations'] as const,
  programs: (organizationId: string) => ['programs', organizationId] as const,
  internships: ['internships'] as const,
  fit: ['fit'] as const,
  goal: ['goal'] as const,
  plan: ['plan'] as const,
  buildRun: ['plan', 'build-run'] as const,
  strategies: ['plan', 'strategies'] as const,
  accepted: ['plan', 'accepted'] as const,
  replan: ['plan', 'replan'] as const,
  feed: ['feed'] as const,
  chat: ['chat'] as const,
  calendar: ['calendar'] as const,
  settings: ['settings'] as const,
  quarantine: ['staff', 'quarantine'] as const,
  staffTargets: ['staff', 'targets'] as const,
  staffEvent: (id: string) => ['staff', 'event', id] as const,
  changes: ['plan-changes'] as const,
}

export const useMe = () => useQuery({ queryKey: keys.me, queryFn: accounts.me, staleTime: 60_000 })

export function useAuthActions() {
  const client = useQueryClient()
  // The answer is the signed-in user: put it in place at once, so a guarded page that opens next
  // does not see the old "nobody" and bounce to the sign-in form. Everything else is refetched.
  const signedIn = (user: User) => {
    client.setQueryData(keys.me, user)
    return client.invalidateQueries({ predicate: (query) => query.queryKey[0] !== keys.me[0] })
  }
  return {
    register: useMutation({ mutationFn: (body: Registration) => accounts.register(body), onSuccess: signedIn }),
    login: useMutation({ mutationFn: (body: { email: string; password: string }) => accounts.login(body), onSuccess: signedIn }),
    logout: useMutation({
      mutationFn: accounts.logout,
      onSuccess: () => {
        client.clear()
        client.setQueryData(keys.me, null)
      },
    }),
  }
}

/** `enabled` is false on the pages a person sees before signing in: there is nobody to ask about yet. */
export const useProfile = (enabled = true) => useQuery({ queryKey: keys.profile, queryFn: domain.getProfile, enabled })

export function useSaveProfile() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (profile: ProfileInput) => domain.saveProfile(profile),
    onSuccess: (profile) => {
      client.setQueryData(keys.profile, profile)
      // Paid tuition decides which gaps the admission screen shows; the region and the rest, which goals fit.
      return Promise.all([client.invalidateQueries({ queryKey: keys.admission }), client.invalidateQueries({ queryKey: keys.fit })])
    },
  })
}

export const useAchievements = () => useQuery({ queryKey: keys.achievements, queryFn: domain.getAchievements })
export const useAchievementOptions = (text: string) =>
  useQuery({ queryKey: keys.achievementOptions(text), queryFn: () => domain.searchAchievementOptions(text) })

export function useAchievementActions() {
  const client = useQueryClient()
  // An olympiad diploma can replace an exam score, so the admission numbers follow the achievements.
  const refresh = () => Promise.all([client.invalidateQueries({ queryKey: keys.achievements }), client.invalidateQueries({ queryKey: keys.admission })])
  return {
    add: useMutation({ mutationFn: (body: NewAchievement) => domain.addAchievement(body), onSuccess: refresh }),
    remove: useMutation({ mutationFn: (id: string) => domain.removeAchievement(id), onSuccess: refresh }),
  }
}

export const useOrganizations = () => useQuery({ queryKey: keys.organizations, queryFn: domain.getOrganizations })
export const usePrograms = (organizationId: string | null) =>
  useQuery({
    queryKey: keys.programs(organizationId ?? ''),
    queryFn: () => domain.getPrograms(organizationId!),
    enabled: organizationId !== null,
  })
/** The open catalog before registration: the same answers give the same preview during the visit. */
export const usePreview = (request: PreviewRequest | null) =>
  useQuery({ queryKey: ['preview', request], queryFn: () => domain.getPreview(request!), enabled: request !== null, staleTime: 5 * 60_000 })
/** A record of the catalog changes rarely: one read serves the whole visit of the screen. */
export const useOpportunity = (id: string | null) =>
  useQuery({ queryKey: ['opportunity', id ?? ''], queryFn: () => domain.getOpportunity(id!), enabled: id !== null, staleTime: 5 * 60_000 })
export const useProgramNames = () => useQuery({ queryKey: ['program-names'], queryFn: domain.getProgramNames, staleTime: 5 * 60_000 })
export const useInternships = () => useQuery({ queryKey: keys.internships, queryFn: domain.getInternships })
/** What in the profile keeps the person from each of these opportunities as a goal. Asked again after the profile changes. */
export const useFit = (opportunityIds: string[]) =>
  useQuery({ queryKey: [...keys.fit, ...opportunityIds], queryFn: () => domain.getFit(opportunityIds), enabled: opportunityIds.length > 0 })
export const useGoal = (enabled = true) => useQuery({ queryKey: keys.goal, queryFn: domain.getGoal, enabled })

/** Strategies that gave no route the last time routes were built here by the planning code. Lives only in memory. */
export const useSkippedStrategies = () =>
  useQuery<SkippedStrategy[]>({ queryKey: keys.skipped, queryFn: () => [], staleTime: Infinity, gcTime: Infinity })

/** Why the agent did not take the last request for routes (it is busy, the day's limit). Lives only in memory. */
export const useBuildStartError = () =>
  useQuery<unknown>({ queryKey: keys.buildStart, queryFn: () => null, staleTime: Infinity, gcTime: Infinity })

/** How often a going run is asked about. */
const RUN_POLL_MS = 1000

/** Calls `onEnd` once when a run that was going on is no longer going on. */
function useRunEnd(active: boolean, onEnd: () => void) {
  const was = useRef(false)
  const handler = useRef(onEnd)
  useEffect(() => {
    handler.current = onEnd
  })
  useEffect(() => {
    if (was.current && !active) handler.current()
    was.current = active
  }, [active])
}

/**
 * Creates the goal and at once asks the agent for routes to compare, so the next screen has something to show.
 * With `build: false` the routes wait: the person first adds what makes them more exact (scores, diplomas).
 */
export function useCreateGoal({ build = true }: { build?: boolean } = {}) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: async (body: NewGoal) => {
      const goal = await domain.createGoal(body)
      client.setQueryData(keys.goal, goal)
      client.setQueryData(keys.skipped, [])
      if (!build) return goal
      // The goal is saved either way. If the agent does not take the request, the next screen says why
      // and offers to ask again or to build the routes without it.
      await domain.startBuild().then(
        () => client.setQueryData(keys.buildStart, null),
        (error: unknown) => client.setQueryData(keys.buildStart, error),
      )
      return goal
    },
    // Also after a failure: the goal may exist while the routes do not.
    onSettled: () =>
      Promise.all([
        client.invalidateQueries({ queryKey: keys.goal }),
        client.invalidateQueries({ queryKey: keys.plan }),
        client.invalidateQueries({ queryKey: keys.admission }),
      ]),
  })
}

/** Asks the agent for routes again: after a refusal, or when the catalog or the profile has changed. */
export function useStartBuild() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: () => domain.startBuild(),
    onMutate: () => client.setQueryData(keys.buildStart, null),
    onSuccess: (run) => {
      client.setQueryData(keys.skipped, [])
      client.setQueryData(keys.buildRun, run)
    },
    onError: (error) => client.setQueryData(keys.buildStart, error),
  })
}

/** Builds the routes by the planning code alone: the way out when the agent cannot answer. */
export function useProposeStrategies() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: () => domain.proposeStrategies(),
    onSuccess: (skipped) => {
      client.setQueryData(keys.skipped, skipped)
      client.setQueryData(keys.buildStart, null)
    },
    onSettled: () => client.invalidateQueries({ queryKey: keys.plan }),
  })
}

/** No goal in mind: the goal "try different things" and a route of easy steps for it. */
export function useStartExploration() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: () => domain.startExploration(),
    onSuccess: (run) => {
      client.setQueryData(keys.buildStart, null)
      client.setQueryData(keys.skipped, [])
      client.setQueryData(keys.buildRun, run)
    },
    onSettled: () => Promise.all([client.invalidateQueries({ queryKey: keys.goal }), client.invalidateQueries({ queryKey: keys.plan })]),
  })
}

/** The latest run that builds routes. Polled while it goes on, so the stages on the screen move. */
export function useBuildRun() {
  const client = useQueryClient()
  const run = useQuery({
    queryKey: keys.buildRun,
    queryFn: domain.getBuildRun,
    refetchInterval: (query) => (isActive(query.state.data) ? RUN_POLL_MS : false),
  })
  // What the run has proposed is read only after it ends.
  useRunEnd(isActive(run.data), () => void client.invalidateQueries({ queryKey: keys.plan }))
  return run
}
export const useStrategies = (enabled: boolean) =>
  useQuery({ queryKey: keys.strategies, queryFn: domain.getStrategies, enabled })
export const useAcceptedVersion = (enabled = true) => useQuery({ queryKey: keys.accepted, queryFn: domain.getAcceptedVersion, enabled })
export const useReplanProposal = (enabled = true) => useQuery({ queryKey: keys.replan, queryFn: domain.getReplanProposal, enabled })

export function usePlanActions() {
  const client = useQueryClient()
  const refresh = () => client.invalidateQueries({ queryKey: keys.plan })
  return {
    // A refused accept (the plan has changed meanwhile) also refreshes: the person must see the fresh state.
    accept: useMutation({
      mutationFn: (input: { versionId: string; basedOnNumber: number | null }) =>
        domain.acceptVersion(input.versionId, input.basedOnNumber),
      onSettled: refresh,
    }),
    reject: useMutation({ mutationFn: (versionId: string) => domain.rejectVersion(versionId), onSettled: refresh }),
    setProgress: useMutation({
      mutationFn: (input: { stepId: string; body: StepProgress }) => domain.setStepProgress(input.stepId, input.body),
      // A finished step adds its result to the achievements.
      onSuccess: () => Promise.all([refresh(), client.invalidateQueries({ queryKey: keys.achievements })]),
    }),
  }
}

export const useExamScores = () => useQuery({ queryKey: keys.examScores, queryFn: domain.getExamScores })

export function useExamScoreActions() {
  const client = useQueryClient()
  const refresh = () => Promise.all([client.invalidateQueries({ queryKey: keys.examScores }), client.invalidateQueries({ queryKey: keys.admission })])
  return {
    add: useMutation({ mutationFn: (body: NewExamScore) => domain.addExamScore(body), onSuccess: refresh }),
    remove: useMutation({ mutationFn: (id: string) => domain.removeExamScore(id), onSuccess: refresh }),
  }
}

export const useAdmission = () => useQuery({ queryKey: keys.admission, queryFn: domain.getAdmission })
/** A scenario stores nothing, so it is a mutation without any cache to refresh. */
export const useWhatIf = () => useMutation({ mutationFn: (body: WhatIfRequest) => domain.whatIf(body) })

/** Polled while the agent picks goals by the reactions. */
export const useFeed = () =>
  useQuery({
    queryKey: keys.feed,
    queryFn: domain.getFeed,
    refetchInterval: (query) => (isActive(query.state.data?.suggestions_run) ? RUN_POLL_MS : false),
  })

export function useReact() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (input: { opportunityId: string; reaction: Reaction }) => domain.react(input.opportunityId, input.reaction),
    onSuccess: (feed) => client.setQueryData(keys.feed, feed),
  })
}

export function useStartGoalSuggestions() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: () => domain.startGoalSuggestions(),
    onSettled: () => client.invalidateQueries({ queryKey: keys.feed }),
  })
}

/** Polled while the agent prepares an answer. */
export function useChat(enabled: boolean) {
  const client = useQueryClient()
  const chat = useQuery({
    queryKey: keys.chat,
    queryFn: domain.getChat,
    enabled,
    refetchInterval: (query) => (query.state.data?.active_run ? RUN_POLL_MS : false),
  })
  // An answer may come with a proposal to change the plan, and news may start a replan.
  useRunEnd(Boolean(chat.data?.active_run), () => void client.invalidateQueries({ queryKey: keys.plan }))
  return chat
}

export function useSendChatMessage() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (content: string) => domain.sendChatMessage(content),
    onSuccess: (chat) => client.setQueryData(keys.chat, chat),
    // A refusal usually means the state has changed (another run goes on): show the fresh one.
    onError: () => client.invalidateQueries({ queryKey: keys.chat }),
  })
}

export const useCalendarUrl = () => useQuery({ queryKey: keys.calendar, queryFn: domain.getCalendarUrl })

export function useRotateCalendarUrl() {
  const client = useQueryClient()
  return useMutation({ mutationFn: domain.rotateCalendarUrl, onSuccess: (url) => client.setQueryData(keys.calendar, url) })
}

export const useTelegramBot = () => useQuery({ queryKey: keys.telegramBot, queryFn: domain.getTelegramBot, staleTime: 5 * 60_000 })
export const useNotificationSettings = () => useQuery({ queryKey: keys.settings, queryFn: domain.getNotificationSettings })

export function useSaveNotificationSettings() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (body: NotificationSettings) => domain.saveNotificationSettings(body),
    onSuccess: (settings) => client.setQueryData(keys.settings, settings),
  })
}

export function useTelegramActions() {
  const client = useQueryClient()
  return {
    createCode: useMutation({ mutationFn: accounts.createTelegramLinkCode }),
    unlink: useMutation({ mutationFn: accounts.unlinkTelegram, onSuccess: () => client.invalidateQueries({ queryKey: keys.me }) }),
  }
}

export const useQuarantine = () => useQuery({ queryKey: keys.quarantine, queryFn: domain.getQuarantine })
export function useQuarantineActions() {
  const client = useQueryClient()
  const refresh = () => client.invalidateQueries({ queryKey: keys.quarantine })
  return {
    accept: useMutation({ mutationFn: (id: string) => domain.acceptQuarantined(id), onSettled: refresh }),
    reject: useMutation({ mutationFn: (id: string) => domain.rejectQuarantined(id), onSettled: refresh }),
  }
}

export const useStaffEventTargets = () => useQuery({ queryKey: keys.staffTargets, queryFn: domain.getStaffEventTargets })

export function useCreateStaffEvent() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (body: StaffEvent) => domain.createStaffEvent(body),
    onSuccess: (event) => client.setQueryData(keys.staffEvent(event.id), event),
  })
}

/** Events are handed to the worker about once a minute, so the screen keeps asking until the event is processed. */
export function useStaffEvent(id: string | null) {
  const client = useQueryClient()
  const event = useQuery({
    queryKey: keys.staffEvent(id ?? ''),
    queryFn: () => domain.getStaffEvent(id!),
    enabled: id !== null,
    refetchInterval: (query) => (query.state.data?.processed ? false : 3000),
  })
  // The staff member's own plan may be among the touched ones.
  useRunEnd(event.data ? !event.data.processed : false, () => void Promise.all([client.invalidateQueries({ queryKey: keys.plan }), client.invalidateQueries({ queryKey: keys.changes })]))
  return event
}

export const usePlanChanges = () => useQuery({ queryKey: keys.changes, queryFn: domain.getPlanChanges })
