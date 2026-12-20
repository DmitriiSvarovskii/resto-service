export function allowLocalLogin(command: string, mode: string, production: boolean) {
  return command === 'serve' && mode === 'localtest' && !production
}
