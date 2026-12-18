/**
 * Bearer token persistence (no Vue dependencies, safe for tests/SSR).
 * The token is the only credential stored client-side; roles and grants
 * always come from the server (`/auth/me`), never from local storage.
 */

const STORAGE_KEY = 'watchtower_token'

export function getToken() {
  try {
    return window.localStorage.getItem(STORAGE_KEY) || ''
  } catch {
    return ''
  }
}

export function setToken(token) {
  try {
    if (token) {
      window.localStorage.setItem(STORAGE_KEY, token)
    } else {
      window.localStorage.removeItem(STORAGE_KEY)
    }
  } catch {
    /* storage unavailable (private mode) — token simply lives in memory */
  }
}

export function clearToken() {
  setToken('')
}
