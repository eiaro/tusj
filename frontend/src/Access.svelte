<script>
  import App from './App.svelte'
  import { access, rememberToken } from './access.svelte.js'
  import { verifyToken } from './api.js'
  import { t } from './i18n.svelte.js'

  let input = $state('')
  let pending = $state(false)
  let error = $state('')

  async function unlock(event) {
    event.preventDefault()
    if (pending) return
    pending = true
    error = ''
    const value = input.trim()
    input = ''
    try {
      await verifyToken(value)
      rememberToken(value)
    } catch (e) {
      error = e.code === 'unauthorized' ? 'auth.invalid' : 'auth.failed'
    } finally {
      pending = false
    }
  }
</script>

{#if access.required}
  <header><h1>Tusj</h1></header>
  <main>
    <form onsubmit={unlock} autocomplete="off">
      <div class="field">
        <label for="token">{t('auth.token')}</label>
        <input id="token" type="password" bind:value={input} autocomplete="off" required disabled={pending} />
        <p class="hint">{t('auth.session')}</p>
      </div>
      {#if error}<p role="alert" class="error">{t(error)}</p>{/if}
      <button class="print" disabled={pending || !input.trim()}>{t('auth.open')}</button>
    </form>
  </main>
{:else}
  <App />
{/if}
