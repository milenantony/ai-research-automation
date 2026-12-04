import { useState } from 'react'

export default function AccountForm({ onSignIn }) {
  const [registering, setRegistering] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function submit(event) {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    setBusy(true)
    setError('')
    try {
      const response = await fetch(registering ? '/auth/register' : '/auth/session', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email: data.get('email'), password: data.get('password') }),
      })
      const result = await response.json().catch(() => null)
      if (!response.ok) {
        throw new Error(typeof result?.detail === 'string' ? result.detail : 'Could not complete your request. Please try again.')
      }
      if (!result?.id) throw new Error('Could not open your session. Please try again.')
      onSignIn(result)
    } catch (failure) {
      setError(failure.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="panel account-panel" aria-labelledby="account-title">
      <div className="account-art" aria-hidden="true">
        <img src={import.meta.env.BASE_URL + 'paperx-sign-in.webp'} alt="" />
      </div>
      <div className="account-content">
        <h1 id="account-title">{registering ? 'Create your PaperX account' : 'Sign in to PaperX'}</h1>
        <p className="account-intro">
          {registering ? 'Start your personal research library.' : 'Open your research library and saved reports.'}
        </p>
        <form className="create-form" onSubmit={submit}>
          <label htmlFor="account-email">Email</label>
          <input id="account-email" name="email" type="email" autoComplete="username" maxLength={254} required />
          <label htmlFor="account-password">Password</label>
          <input id="account-password" name="password" type="password"
            autoComplete={registering ? 'new-password' : 'current-password'}
            minLength={12} maxLength={128} required />
          {registering && <small>Use at least 12 characters.</small>}
          {error && <p className="error" role="alert">{error}</p>}
          <button className="primary-action" disabled={busy} type="submit">
            {busy ? (registering ? 'Creating account…' : 'Signing in…') : (registering ? 'Create account' : 'Sign in')}
          </button>
          <button className="account-switch" type="button" disabled={busy} onClick={() => {
            setError('')
            setRegistering((previous) => !previous)
          }}>
            {registering ? 'I already have an account' : 'Create an account'}
          </button>
        </form>
      </div>
    </section>
  )
}
