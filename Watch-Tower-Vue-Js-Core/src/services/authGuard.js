/**
 * Route access rules for the findings workspace. Pure logic (no vue-router)
 * so it can be unit-tested directly; the server re-checks every request.
 */
import { getToken } from './tokenStore'

/**
 * @param {{ meta?: Record<string, any>, fullPath?: string }} to
 * @returns {true | { path: string, query?: Record<string, string> }}
 */
export function evaluateRoute(to) {
  const authed = getToken() !== ''
  const meta = to?.meta ?? {}

  if (meta.requiresAuth && !authed) {
    return { path: '/login', query: { redirect: to.fullPath || '/' } }
  }
  if (meta.guestOnly && authed) {
    return { path: '/findings' }
  }

  return true
}
