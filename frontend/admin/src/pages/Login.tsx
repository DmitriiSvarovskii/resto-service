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
  login: z.string().trim().regex(/^[A-Za-z0-9._-]{3,64}$/, '3–64 символа: латиница, цифры, точка, дефис или подчёркивание.'),
  password: z.string().min(1, 'Введите пароль.').refine(value => Array.from(value).length <= 128, 'Не более 128 символов.'),
})

export function Login() {
  const [guard] = useState(exclusive)
  const [visible, show] = useState(false)
  const { register, handleSubmit, setError, formState: { errors, isSubmitting } } =
    useForm<z.infer<typeof schema>>({ resolver: zodResolver(schema) })

  const submit = handleSubmit(async values => {
    try { await login(values) }
    catch (error) {
      setError('root', { message: error instanceof ApiError ? error.message : 'Не удалось войти.' })
    }
  })

  return <main className="login">
    <aside><b className="flex items-center gap-3"><Utensils /> Resto Service</b>
      <h1>Управление<br />рестораном</h1><div className="rings" /></aside>
    <form onSubmit={event => { event.preventDefault(); void guard(() => submit(event)) }} noValidate>
      <b className="mobile-logo">Resto Service</b>
      <h2>Вход в панель</h2><p>Используйте учётную запись администратора.</p>
      {passwordChanged && <div role="status" className="notice success">Пароль изменён. Войдите с новым паролем.</div>}
      <label htmlFor="login">Логин</label>
      <Input id="login" autoComplete="username" {...register('login')} aria-invalid={!!errors.login}
        aria-describedby={errors.login ? 'login-error' : undefined} />
      {errors.login && <small id="login-error" role="alert">{errors.login.message}</small>}
      <label htmlFor="password">Пароль</label>
      <div className="relative">
        <Input id="password" className="password" type={visible ? 'text' : 'password'}
          autoComplete="current-password" {...register('password')} aria-invalid={!!errors.password}
          aria-describedby={errors.password || errors.root ? 'login-password-error' : undefined} />
        <button type="button" className="icon eye" onClick={() => show(!visible)}
          aria-label={visible ? 'Скрыть пароль' : 'Показать пароль'}>{visible ? <EyeOff /> : <Eye />}</button>
      </div>
      {(errors.password || errors.root) && <small id="login-password-error" role="alert">{errors.password?.message || errors.root?.message}</small>}
      <Button disabled={isSubmitting}>{isSubmitting ? 'Вход…' : 'Войти'}</Button>
    </form>
  </main>
}
