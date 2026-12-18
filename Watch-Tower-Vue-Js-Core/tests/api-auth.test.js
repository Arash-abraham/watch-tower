import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// Real API client (not mocked here): Authorization header, 401 handling.
import { ApiError, api } from '../src/services/api'
import { evaluateRoute } from '../src/services/authGuard'
import { clearToken, getToken, setToken } from '../src/services/tokenStore'

function jsonResponse(body, { ok = true, status = 200, headers = {} } = {}) {
  return {
    ok,
    status,
    headers: { get: (name) => headers[name] ?? null },
    json: () => Promise.resolve(body),
    blob: () => Promise.resolve({ size: JSON.stringify(body).length }),
  }
}

beforeEach(() => {
  clearToken()
})

afterEach(() => {
  clearToken()
  vi.unstubAllGlobals()
})

describe('api client authentication', () => {
  it('attaches the Authorization header when a token exists', async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ data: [] }))
    vi.stubGlobal('fetch', fetchMock)
    setToken('secret-token')

    await api.findings()

    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toContain('/api/v2.1/findings')
    expect(init.headers.Authorization).toBe('Bearer secret-token')
  })

  it('omits the Authorization header without a token', async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ data: [] }))
    vi.stubGlobal('fetch', fetchMock)

    await api.stats()

    const [, init] = fetchMock.mock.calls[0]
    expect(init.headers.Authorization).toBeUndefined()
  })

  it('drops the token and emits wt:unauthorized on 401', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValue(jsonResponse({ message: 'Unauthenticated.' }, { ok: false, status: 401 }))
    vi.stubGlobal('fetch', fetchMock)
    setToken('expired-token')

    const listener = vi.fn()
    window.addEventListener('wt:unauthorized', listener)

    await expect(api.findings()).rejects.toMatchObject({ status: 401 })

    expect(getToken()).toBe('')
    expect(listener).toHaveBeenCalledTimes(1)

    window.removeEventListener('wt:unauthorized', listener)
  })

  it('treats login 401 as a normal credential error without the expiry event', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValue(jsonResponse({ message: 'Invalid credentials.' }, { ok: false, status: 401 }))
    vi.stubGlobal('fetch', fetchMock)

    const listener = vi.fn()
    window.addEventListener('wt:unauthorized', listener)

    await expect(api.login('a@b.c', 'wrong')).rejects.toMatchObject({ status: 401 })

    expect(listener).not.toHaveBeenCalled()

    window.removeEventListener('wt:unauthorized', listener)
  })

  it('surfaces the server message on 403', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValue(jsonResponse({ message: 'No program read access.' }, { ok: false, status: 403 }))
    vi.stubGlobal('fetch', fetchMock)

    await expect(api.findings()).rejects.toMatchObject({
      status: 403,
      message: 'No program read access.',
    })
    expect(getToken()).toBe('')
  })

  it('reports unreachable API as status 0', async () => {
    const fetchMock = vi.fn().mockRejectedValue(new TypeError('network down'))
    vi.stubGlobal('fetch', fetchMock)

    await expect(api.stats()).rejects.toMatchObject({ status: 0 })
    expect(api.stats).toBeTypeOf('function')
  })

  it('parses export filenames from Content-Disposition', async () => {
    setToken('t')
    const fetchMock = vi.fn().mockResolvedValue(
      jsonResponse({ note: 'x' }, {
        headers: { 'Content-Disposition': 'attachment; filename="watchtower-report-abc-v2.md"' },
      })
    )
    vi.stubGlobal('fetch', fetchMock)

    const result = await api.exportFindingReport('abc', 'markdown')
    expect(result.filename).toBe('watchtower-report-abc-v2.md')
    expect(result.blob).toBeDefined()
  })
})

describe('auth guard', () => {
  it('protects findings routes and bounces guests off login', () => {
    expect(evaluateRoute({ meta: { requiresAuth: true }, fullPath: '/findings/f1' })).toEqual({
      path: '/login',
      query: { redirect: '/findings/f1' },
    })
    expect(evaluateRoute({ meta: {}, fullPath: '/dashboard' })).toBe(true)

    setToken('t')
    expect(evaluateRoute({ meta: { requiresAuth: true }, fullPath: '/findings' })).toBe(true)
    expect(evaluateRoute({ meta: { guestOnly: true } })).toEqual({ path: '/findings' })
  })
})

describe('error classes', () => {
  it('keeps ApiError status for branching', () => {
    const error = new ApiError('boom', 409)
    expect(error).toBeInstanceOf(Error)
    expect(error.status).toBe(409)
  })
})
