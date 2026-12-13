// One tab's credential. If browser storage is blocked, keep it only in memory.
const key = 'tusj.token'
let token = ''
try { token = sessionStorage.getItem(key) ?? '' } catch {}

export const access = $state({ required: false })

export function currentToken() {
  return token
}

export function rememberToken(value) {
  token = value
  try { sessionStorage.setItem(key, value) } catch {}
  access.required = false
}

export function forgetToken() {
  token = ''
  try { sessionStorage.removeItem(key) } catch {}
  access.required = true
}
