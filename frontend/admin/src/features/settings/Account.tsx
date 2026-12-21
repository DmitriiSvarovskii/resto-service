import { tr, renderMessage } from '@/i18n'
import { Language } from '@/i18n/Language'
import { useDraft } from '@/hooks/useDraft'
import { ApiError } from '@/api/http'
import { useState } from 'react'
import { Eye, EyeOff } from 'lucide-react'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { Button, Input } from '@/components/ui'
import { changePassword, useSession } from '@/features/auth/session'
import { exclusive } from '@/utils'
import { passwordSchema, type PasswordForm } from './password'

const labels = {
  current_password: 'account.currentPassword', new_password: 'account.newPassword', confirmation: 'account.confirmNewPassword',
} as const

export function Account() {
  const session = useSession()
  const [guard] = useState(exclusive)
  const [visible, show] = useState<Partial<Record<keyof PasswordForm, boolean>>>({})
  const { register, handleSubmit, setError, formState: { errors, isSubmitting, isDirty } } =
    useForm<PasswordForm>({
      resolver: zodResolver(passwordSchema),
      defaultValues: { current_password: '', new_password: '', confirmation: '' },
    })
  useDraft(isDirty, isSubmitting)
  if (!session || session instanceof Error) return null
  const { user } = session
  const submit = handleSubmit(async values => {
    try { await changePassword(values) }
    catch (error) {
      const field = error instanceof ApiError && error.code === 'CURRENT_PASSWORD_INVALID'
        ? 'current_password' : 'root'
      setError(field, { message: error instanceof ApiError ? error.message : 'account.couldNotChangeYourPassword' },
        { shouldFocus: field !== 'root' })
    }
  })

  return <section className="panel account-panel">
    <header className="panel-head"><div><h2>{user.first_name} {user.last_name}</h2><p>{tr('account.username')} {user.login}</p></div></header>
    <form className="settings-body" noValidate onSubmit={event => { event.preventDefault(); void guard(() => submit(event)) }}>
      <Language account />
      <h2>{tr('account.changePassword')}</h2>
      <p>{tr('account.yourNewPasswordMustBe15')}</p>
      {(Object.keys(labels) as (keyof PasswordForm)[]).map(key =>
        <div key={key}>
          <label htmlFor={key}>{tr(labels[key])}</label>
          <div className="relative">
            <Input id={key} type={visible[key] ? 'text' : 'password'} disabled={isSubmitting}
              autoComplete={key === 'current_password' ? 'current-password' : 'new-password'}
              aria-invalid={!!errors[key]} aria-describedby={errors[key] ? key + '-error' : undefined} {...register(key)} />
            <button type="button" className="icon eye" aria-label={tr(visible[key] ? 'account.hide' : 'account.show', { field: tr(labels[key]).toLowerCase() })}
              onClick={() => show({ ...visible, [key]: !visible[key] })}>
              {visible[key] ? <EyeOff /> : <Eye />}
            </button>
          </div>
          {errors[key] && <small id={key + '-error'} role="alert">{renderMessage(errors[key]?.message)}</small>}
        </div>)}
      {errors.root && <div className="notice danger" role="alert">{renderMessage(errors.root.message)}</div>}
      <Button disabled={isSubmitting}>{isSubmitting ? tr('catalog.saving') : tr('account.updatePassword')}</Button>
    </form>
  </section>
}
