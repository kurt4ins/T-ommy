import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { useState } from 'react'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'

import { useAcceptedVersion, useGoal, useMe, useProfile } from './api/hooks'
import { AnalyticsIdentity } from './features/analytics/AnalyticsIdentity'
import { readDraft, readIntent } from './features/onboarding/draft'
import { NotFound, Shell } from './layout/Shell'
import { Achievements } from './screens/Achievements'
import { Admission } from './screens/Admission'
import { Conditions } from './screens/Conditions'
import { Login, Register } from './screens/Auth'
import { Feed } from './screens/Feed'
import { GoalDetails } from './screens/GoalDetails'
import { GoalSetup } from './screens/GoalSetup'
import { Home as HomeScreen } from './screens/Home'
import { Onboarding } from './screens/Onboarding'
import { OnboardingPreview } from './screens/OnboardingPreview'
import { Profile } from './screens/Profile'
import { Replan } from './screens/Replan'
import { RouteScreen } from './screens/RouteScreen'
import { Staff } from './screens/Staff'
import { Strategies } from './screens/Strategies'
import { LoadError, Spinner } from './ui'

/** Sends the person to the next thing to do: onboarding, goal, strategies or the route. */
function Home() {
  const me = useMe()
  const signedIn = Boolean(me.data)
  const profile = useProfile(signedIn)
  const goal = useGoal(signedIn)
  const accepted = useAcceptedVersion(signedIn)

  if (me.isPending) return <Spinner />
  if (me.isError) return <LoadError error={me.error} onRetry={() => void me.refetch()} />
  if (!signedIn) return <Navigate to="/start" replace />
  if (profile.isPending || goal.isPending || accepted.isPending) return <Spinner />
  const failed = [profile, goal, accepted].find((query) => query.isError)
  if (failed) return <LoadError error={failed.error} onRetry={() => void failed.refetch()} />
  // Registered after the two answers but left before the conditions: continue from there.
  if (!profile.data) return <Navigate to={readDraft() ? '/conditions' : '/start'} replace />
  if (accepted.data) return <Navigate to="/home" replace />
  if (goal.data) return <Navigate to="/strategies" replace />
  // The catalog has no college programs yet, so this goal starts from the feed: reactions there lead to a route.
  return <Navigate to={readIntent() === 'college' ? '/feed' : '/goal'} replace />
}

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/" element={<Home />} />
      <Route path="/start" element={<Onboarding />} />
      <Route path="/start/preview" element={<OnboardingPreview />} />
      <Route path="/conditions" element={<Conditions />} />
      <Route path="/register" element={<Register />} />
      <Route path="/login" element={<Login />} />
      <Route element={<Shell />}>
        <Route path="/home" element={<HomeScreen />} />
        <Route path="/achievements" element={<Achievements />} />
        <Route path="/goal" element={<GoalSetup />} />
        <Route path="/goal/details" element={<GoalDetails />} />
        <Route path="/strategies" element={<Strategies />} />
        <Route path="/route" element={<RouteScreen />} />
        <Route path="/replan" element={<Replan />} />
        <Route path="/admission" element={<Admission />} />
        <Route path="/feed" element={<Feed />} />
        <Route path="/profile" element={<Profile />} />
        <Route path="/staff" element={<Staff />} />
      </Route>
      <Route path="*" element={<NotFound />} />
    </Routes>
  )
}

export function App() {
  const [client] = useState(
    () => new QueryClient({ defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false } } }),
  )
  return (
    <QueryClientProvider client={client}>
      <AnalyticsIdentity />
      <BrowserRouter>
        <AppRoutes />
      </BrowserRouter>
    </QueryClientProvider>
  )
}
