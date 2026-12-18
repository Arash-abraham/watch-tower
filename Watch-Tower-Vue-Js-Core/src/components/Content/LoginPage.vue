<template>
  <div class="flex min-h-[70vh] items-center justify-center px-4 py-24">
    <div class="w-full max-w-md">
      <div class="panel p-8">
        <div class="mb-6 text-center">
          <div class="mx-auto mb-4 grid h-14 w-14 place-items-center rounded-2xl border border-cyan-400/30 bg-cyan-400/10">
            <svg class="h-7 w-7 text-cyan-300" fill="none" stroke="currentColor" viewBox="0 0 24 24" stroke-width="1.5">
              <path stroke-linecap="round" stroke-linejoin="round"
                d="M16.5 10.5V6.75a4.5 4.5 0 10-9 0v3.75m-.75 11.25h10.5a2.25 2.25 0 002.25-2.25v-6.75a2.25 2.25 0 00-2.25-2.25H6.75a2.25 2.25 0 00-2.25 2.25v6.75a2.25 2.25 0 002.25 2.25z" />
            </svg>
          </div>
          <h1 class="text-2xl font-extrabold tracking-tight text-white">Sign in</h1>
          <p class="mt-1.5 text-[13px] text-gray-500">
            Accounts are provisioned by an operator — there is no self-registration.
          </p>
        </div>

        <form class="flex flex-col gap-4" novalidate @submit.prevent="submit">
          <label class="block">
            <span class="mb-1.5 block font-mono text-[10px] uppercase tracking-widest text-gray-500">E-mail</span>
            <input
              v-model.trim="email"
              type="email"
              name="email"
              autocomplete="username"
              required
              class="field"
              placeholder="analyst@example.com"
            />
          </label>

          <label class="block">
            <span class="mb-1.5 block font-mono text-[10px] uppercase tracking-widest text-gray-500">Password</span>
            <input
              v-model="password"
              type="password"
              name="password"
              autocomplete="current-password"
              required
              class="field"
              placeholder="••••••••"
            />
          </label>

          <p
            v-if="error"
            role="alert"
            class="rounded-lg border border-red-400/30 bg-red-500/10 px-3 py-2 text-[13px] text-red-300"
          >
            {{ error }}
          </p>

          <button type="submit" class="btn-primary w-full" :disabled="busy || !email || !password">
            <span
              v-if="busy"
              class="h-3.5 w-3.5 border-2 border-slate-950/40 border-t-slate-950 rounded-full animate-spin"
            ></span>
            {{ busy ? 'Signing in…' : 'Sign in' }}
          </button>
        </form>

        <p class="mt-5 text-center font-mono text-[10px] uppercase tracking-widest text-gray-600">
          watch tower · findings workspace
        </p>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ApiError } from '../../services/api'
import { login } from '../../services/session'

const route = useRoute()
const router = useRouter()

const email = ref('')
const password = ref('')
const busy = ref(false)
const error = ref(null)

async function submit() {
  if (busy.value) return
  busy.value = true
  error.value = null
  try {
    await login(email.value, password.value)
    const redirect = typeof route.query.redirect === 'string' ? route.query.redirect : '/findings'
    await router.replace(redirect)
  } catch (exception) {
    error.value =
      exception instanceof ApiError && exception.status === 401
        ? 'Invalid e-mail or password.'
        : exception instanceof ApiError && exception.status === 0
          ? 'Cannot reach the API. Is the backend running?'
          : exception?.message || 'Sign-in failed.'
  } finally {
    busy.value = false
  }
}
</script>
