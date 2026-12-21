import { tr, renderMessage } from '@/i18n'
import { Language } from '@/i18n/Language'
import { exclusive } from '@/utils'
import { useState } from 'react'
import { Eye, EyeOff, Utensils } from 'lucide-react'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import { login, passwordChanged } from '@/features/auth/session'
import { ApiError } from '@/api/http'
import { Button, Input } from '@/components/ui'

const schema = z.object({
  login: z.string().trim().regex(/^[A-Za-z0-9._-]{3,64}$/, 'auth.use364LatinLettersDigits'),
  password: z.string().min(1, 'auth.enterYourPassword').refine(value => Array.from(value).length <= 128, 'auth.useNoMoreThan128Characters'),
})

export function Login() {
  const [guard] = useState(exclusive)
  const [visible, show] = useState(false)
  const { register, handleSubmit, setError, formState: { errors, isSubmitting } } =
    useForm<z.infer<typeof schema>>({ resolver: zodResolver(schema) })

  const submit = handleSubmit(async values => {
    try { await login(values) }
    catch (error) {
      setError('root', { message: error instanceof ApiError ? error.message : 'auth.couldNotSignIn' })
    }
  })

  return <main className="login">
    <aside><b className="flex items-center gap-3"><Utensils /> Resto Service</b>
      <h1>{tr('auth.heading')}</h1><div className="rings" /></aside>
    <form onSubmit={event => { event.preventDefault(); void guard(() => submit(event)) }} noValidate>
      <Language />
      <b className="mobile-logo">Resto Service</b>
      <h2>{tr('auth.adminSignIn')}</h2><p>{tr('auth.useYourAdministratorAccount')}</p>
      {passwordChanged && <div role="status" className="notice success">{tr('auth.passwordChangedSignInWithYour')}</div>}
      <label htmlFor="login">{tr('auth.username')}</label>
      <Input id="login" autoComplete="username" {...register('login')} aria-invalid={!!errors.login}
        aria-describedby={errors.login ? 'login-error' : undefined} />
      {errors.login && <small id="login-error" role="alert">{renderMessage(errors.login.message)}</small>}
      <label htmlFor="password">{tr('auth.password')}</label>
      <div className="relative">
        <Input id="password" className="password" type={visible ? 'text' : 'password'}
          autoComplete="current-password" {...register('password')} aria-invalid={!!errors.password}
          aria-describedby={errors.password || errors.root ? 'login-password-error' : undefined} />
        <button type="button" className="icon eye" onClick={() => show(!visible)}
          aria-label={visible ? tr('auth.hidePassword') : tr('auth.showPassword')}>{visible ? <EyeOff /> : <Eye />}</button>
      </div>
      {(errors.password || errors.root) && <small id="login-password-error" role="alert">{renderMessage(errors.password?.message || errors.root?.message)}</small>}
      <Button disabled={isSubmitting}>{isSubmitting ? tr('auth.signingIn') : tr('auth.signIn')}</Button>
    </form>
  </main>
}
