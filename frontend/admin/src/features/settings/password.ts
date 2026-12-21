import { msg } from '@/i18n'
import { z } from 'zod'

function password(min: number) {
  return z.string().refine(value => {
    const length = Array.from(value).length
    return length >= min && length <= 128 && !value.includes(String.fromCharCode(0)) &&
      !/[\uD800-\uDFFF]/u.test(value)
  }, msg('validation.password', { min }))
}

export const passwordSchema = z.object({
  current_password: password(1), new_password: password(15), confirmation: password(15),
}).refine(value => value.current_password !== value.new_password, {
  path: ['new_password'], message: 'validation.chooseAPasswordDifferentFromYour',
}).refine(value => value.new_password === value.confirmation, {
  path: ['confirmation'], message: 'validation.passwordsDoNotMatch',
})
export type PasswordForm = z.infer<typeof passwordSchema>
export type PasswordBody = Omit<PasswordForm, 'confirmation'>

export async function replacePassword(values: PasswordForm, send: (body: PasswordBody) => Promise<void>,
  terminate: () => void) {
  await send({ current_password: values.current_password, new_password: values.new_password })
  terminate()
}
