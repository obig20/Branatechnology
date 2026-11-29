'use client'

import { zodResolver } from '@hookform/resolvers/zod'
import { ArrowRight, CircleDollarSign, ShieldCheck } from 'lucide-react'
import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { z } from 'zod'
import { Button } from '@/components/ui/button'
import { apiRequest, getErrorMessage, storeTokenFromResponse } from '@/lib/api'
import { t, type Language } from '@/lib/i18n'

const loginSchema = z.object({ identifier: z.string().min(1, 'Enter your phone number or email.'), password: z.string().min(1, 'Enter your password.') })
const registerSchema = z.object({
  shopName: z.string().min(2, 'Enter your shop name.'),
  ownerName: z.string().min(2, 'Enter the owner name.'),
  identifier: z.string().min(3, 'Enter a phone number or email.'),
  password: z.string().min(8, 'Use at least 8 characters.'),
  telebirrAccount: z.string().optional(),
  cbeAccount: z.string().optional(),
  termsAccepted: z.boolean().refine(Boolean, 'Accept the terms to continue.'),
})

type LoginValues = z.infer<typeof loginSchema>
type RegisterValues = z.infer<typeof registerSchema>

export function AuthScreen({ language, onLanguageChange, errorText, onSuccess }: {
  language: Language
  onLanguageChange: (language: Language) => void
  errorText?: string
  onSuccess: () => void
}) {
  const [registering, setRegistering] = useState(() => {
    if (typeof window === 'undefined') return false
    return new URLSearchParams(window.location.search).get('mode') === 'register'
  })
  const [serverError, setServerError] = useState<string | null>(null)
  const loginForm = useForm<LoginValues>({ resolver: zodResolver(loginSchema), defaultValues: { identifier: '', password: '' } })
  const registerForm = useForm<RegisterValues>({
    resolver: zodResolver(registerSchema),
    defaultValues: { shopName: '', ownerName: '', identifier: '', password: '', telebirrAccount: '', cbeAccount: '', termsAccepted: false },
  })

  async function login(values: LoginValues) {
    setServerError(null)
    try {
      const response = await apiRequest('/api/v1/auth/login', { method: 'POST', body: JSON.stringify(values) })
      storeTokenFromResponse(response)
      onSuccess()
    } catch (error) {
      setServerError(getErrorMessage(error))
    }
  }

  async function register(values: RegisterValues) {
    setServerError(null)
    try {
      const response = await apiRequest('/api/v1/auth/register-shop', {
        method: 'POST',
        body: JSON.stringify({
          shopName: values.shopName,
          ownerName: values.ownerName,
          identifier: values.identifier,
          password: values.password,
          ...(values.telebirrAccount ? { telebirrAccount: values.telebirrAccount } : {}),
          ...(values.cbeAccount ? { cbeAccount: values.cbeAccount } : {}),
          termsAccepted: true,
          termsAcceptedAt: new Date().toISOString(),
        }),
      })
      storeTokenFromResponse(response)
      onSuccess()
    } catch (error) {
      setServerError(getErrorMessage(error))
    }
  }

  return (
    <main className="auth-screen">
      <section className="auth-art-panel">
        <div className="auth-brand"><span className="brand-symbol"><CircleDollarSign /></span><span>daily<span className="brand-light">close</span></span></div>
        <div className="auth-art-content">
          <span className="auth-kicker">BRANA TECHNOLOGY</span>
          <h1>Every day, <span>accounted for.</span></h1>
          <p>One calm place to run your shop, keep stock moving, and close the books with confidence.</p>
        </div>
        <div className="auth-art-footer auth-trust"><ShieldCheck /><span>Built for the way Ethiopian businesses work.</span></div>
      </section>
      <section className="auth-form-panel">
        <div className="auth-locale">
          <button className={language === 'en' ? 'language-active' : ''} onClick={() => onLanguageChange('en')}>EN</button>
          <span aria-hidden="true">/</span>
          <button className={language === 'am' ? 'language-active' : ''} onClick={() => onLanguageChange('am')}>አማ</button>
        </div>
        <div className="auth-form-wrap">
          <span className="auth-mobile-brand"><CircleDollarSign /> DAILY CLOSE</span>
          <p className="eyebrow">{registering ? 'GET STARTED' : 'WELCOME BACK'}</p>
          <h2>{registering ? t('createAccount', language) : t('signIn', language)}</h2>
          <p className="auth-subtitle">{registering ? 'Set up your shop workspace.' : 'Sign in to continue to your shop.'}</p>

          {serverError && <div className="inline-alert inline-alert-error" role="alert">{serverError}</div>}
          {errorText && <div className="inline-alert inline-alert-error" role="alert">{errorText}</div>}

          {registering ? (
            <form className="form-stack" onSubmit={registerForm.handleSubmit(register)}>
              <label className="form-field"><span>{t('shopName', language)}</span><input {...registerForm.register('shopName')} autoComplete="organization" />{registerForm.formState.errors.shopName && <small>{registerForm.formState.errors.shopName.message}</small>}</label>
              <label className="form-field"><span>{t('ownerName', language)}</span><input {...registerForm.register('ownerName')} autoComplete="name" />{registerForm.formState.errors.ownerName && <small>{registerForm.formState.errors.ownerName.message}</small>}</label>
              <label className="form-field"><span>{t('identifier', language)}</span><input {...registerForm.register('identifier')} autoComplete="username" />{registerForm.formState.errors.identifier && <small>{registerForm.formState.errors.identifier.message}</small>}</label>
              <label className="form-field"><span>{t('password', language)}</span><input {...registerForm.register('password')} type="password" autoComplete="new-password" />{registerForm.formState.errors.password && <small>{registerForm.formState.errors.password.message}</small>}</label>
              <div className="form-row">
                <label className="form-field"><span>{t('telebirrAccount', language)}</span><input {...registerForm.register('telebirrAccount')} /></label>
                <label className="form-field"><span>{t('cbeAccount', language)}</span><input {...registerForm.register('cbeAccount')} /></label>
              </div>
              <label className="checkbox-field"><input type="checkbox" {...registerForm.register('termsAccepted')} /><span>{t('acceptTerms', language)}</span></label>
              {registerForm.formState.errors.termsAccepted && <small>{registerForm.formState.errors.termsAccepted.message}</small>}
              <Button type="submit" size="lg" disabled={registerForm.formState.isSubmitting}>{registerForm.formState.isSubmitting ? 'Creating account…' : t('register', language)}<ArrowRight data-icon="inline-end" /></Button>
            </form>
          ) : (
            <form className="form-stack" onSubmit={loginForm.handleSubmit(login)}>
              <label className="form-field"><span>{t('identifier', language)}</span><input {...loginForm.register('identifier')} autoComplete="username" inputMode="email" />{loginForm.formState.errors.identifier && <small>{loginForm.formState.errors.identifier.message}</small>}</label>
              <label className="form-field"><span>{t('password', language)}</span><input {...loginForm.register('password')} type="password" autoComplete="current-password" />{loginForm.formState.errors.password && <small>{loginForm.formState.errors.password.message}</small>}</label>
              <Button type="submit" size="lg" disabled={loginForm.formState.isSubmitting}>{loginForm.formState.isSubmitting ? 'Signing in…' : t('login', language)}<ArrowRight data-icon="inline-end" /></Button>
            </form>
          )}

          <p className="auth-switch">
            {registering ? 'Already have an account?' : 'New to Daily Close?'}{' '}
            <button onClick={() => { setRegistering(!registering); setServerError(null) }}>{registering ? 'Sign in' : 'Create an account'}</button>
          </p>
          <p className="auth-legal auth-footnote">Your credentials are sent directly to your shop&apos;s existing Daily Close service.</p>
        </div>
      </section>
    </main>
  )
}
