import type { PasswordBody, PasswordForm } from './password'

export async function replacePassword(values: PasswordForm, send: (body: PasswordBody) => Promise<void>,
  terminate: () => void) {
  await send({ current_password: values.current_password, new_password: values.new_password })
  terminate()
}
