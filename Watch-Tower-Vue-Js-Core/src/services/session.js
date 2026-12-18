/**
 * Reactive session state. The server is the source of truth for identity,
 * system role and program grants — see /auth/me. On 401 the token is
 * dropped and listeners (router) react via the `wt:unauthorized` event.
 */
import { computed, ref } from 'vue'
import { api } from './api'
import { clearToken, getToken, setToken } from './tokenStore'

export const user = ref(null)
export const sessionLoading = ref(false)

export const isLoggedIn = computed(() => getToken() !== '')
export const isOperator = computed(() => user.value?.system_role === 'operator')

export async function login(email, password) {
  const result = await api.login(email, password)
  // The API wraps payloads as { data: { token, user } }.
  setToken(result.data.token)
  user.value = result.data.user ?? null
  return result.data.user
}

export async function logout() {
  try {
    if (getToken()) {
      await api.logout()
    }
  } catch {
    /* token may already be invalid — clearing locally is still correct */
  }
  clearToken()
  user.value = null
}

/** Refresh /auth/me; returns null when unauthenticated. */
export async function fetchMe() {
  if (!getToken()) {
    user.value = null
    return null
  }
  sessionLoading.value = true
  try {
    const result = await api.me()
    user.value = result.data ?? null
    return user.value
  } catch (error) {
    if (error?.status === 401 || error?.status === 403) {
      clearToken()
      user.value = null
    }
    return null
  } finally {
    sessionLoading.value = false
  }
}

export function handleUnauthorized() {
  clearToken()
  user.value = null
}
