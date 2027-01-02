import { createContext, useContext, useSyncExternalStore } from 'react'
import type { Session, State } from './session.ts'

export const SessionContext = createContext<Session | null>(null)

export function useSession(): Session {
  const session = useContext(SessionContext)
  if (!session) throw new Error('SessionContext is missing')
  return session
}

export function useSessionState(): State {
  const session = useSession()
  return useSyncExternalStore(session.subscribe, session.getState)
}
