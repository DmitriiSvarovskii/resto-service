import axios from 'axios'

const statuses: Record<number, string> = {
  0: 'Нет связи с сервером. Проверьте подключение.',
  400: 'Проверьте параметры запроса.',
  401: 'Требуется повторный вход.',
  403: 'Недостаточно прав для этого действия.',
  404: 'Запись не найдена. Обновите список.',
  408: 'Время ожидания истекло.',
  409: 'Данные изменились. Сверьте актуальные значения.',
  422: 'Проверьте введённые данные.',
  429: 'Слишком много запросов. Повторите позже.',
  500: 'Ошибка сервера. Повторите позже.',
  503: 'Сервис временно недоступен.',
}

const messages: Record<string, string> = {
  DATABASE_BUSY: 'База данных занята. Повторите попытку позже.',
  DATABASE_UNAVAILABLE: 'База данных временно недоступна.',
  TIMEOUT: 'Сервер не ответил вовремя.',
  LOGIN_CHANGED: 'В браузере другая сессия. Проверьте логин перед новым входом.',
  SAVE_PENDING: 'Дождитесь сохранения предыдущего изменения.',
  CREATE_CANCELLED: 'Повторное создание отменено. Проверьте список.',
  SETTINGS_CHANGED: 'Настройки изменились. Сбросьте правки и проверьте актуальные значения.',
  ASSIGNMENTS_CHANGED: 'Назначения уже изменены. Сбросьте изменения и проверьте актуальный список.',
  EDIT_CONFLICT: 'Данные изменены другим администратором. Сверьте изменения и заново откройте форму.',
  CURRENT_PASSWORD_INVALID: 'Текущий пароль неверен.',
  ANALYTICS_CHANGED: 'Часовой пояс изменён. Обновите обзор.',
  ANALYTICS_TIMEZONE_UNAVAILABLE: 'Часовой пояс ресторана недоступен.',
  INVALID_COORDINATES: 'Укажите обе координаты или очистите обе.',
  INVALID_CREDENTIALS: 'Неверный логин или пароль.',
  CSRF_FAILED: 'Не удалось подтвердить запрос. Обновите страницу.',
  SOURCE_REQUIRED: 'Проверьте разрешённый адрес панели.',
  AUTH_RATE_LIMITED: 'Слишком много попыток. Попробуйте позже.',
  AUTH_BUSY: 'Сервис входа занят. Попробуйте позже.',
  VALIDATION_ERROR: 'Проверьте введённые данные.',
  ADMIN_REQUIRED: 'Нет доступа к панели.',
  ADMIN_SESSION_INVALID: 'Сессия завершена. Войдите снова.',
  REJECTION_REASON_REQUIRED: 'Укажите причину отклонения.',
  GROUP_NOT_FOUND: 'Группа не найдена. Обновите список назначений.',
  INVALID_SELECTION_LIMITS: 'Минимум не может превышать максимум.',
  CATEGORY_CYCLE: 'Перемещение создаст цикл. Выберите другую категорию.',
  CATALOG_ENTRY_NOT_FOUND: 'Запись каталога не найдена. Обновите список.',
  ADMIN_ACCESS_EXPIRED: 'Срок доступа истёк. Проверьте данные перед повтором.',
  ADMIN_AUTH_REQUIRED: 'Требуется повторный вход.',
  ORDER_NOT_FOUND: 'Заказ не найден.',
}

export class ApiError extends Error {
  readonly uncertain: boolean
  constructor(readonly status: number, readonly code: string, retry?: number, writing = false) {
    const uncertain = writing && (!status || status === 408 || status >= 500) &&
      !['DATABASE_BUSY', 'AUTH_BUSY'].includes(code)
    const known = Object.hasOwn(messages, code) ? messages[code] : undefined
    const text = uncertain ? 'Результат операции неизвестен. Сверьте данные перед повтором.'
      : known ?? statuses[status] ?? 'Не удалось выполнить запрос.'
    super(text + (retry && Number.isSafeInteger(retry) && retry > 0 ? ' Через ' + retry + ' с.' : ''))
    this.uncertain = uncertain
  }
}

export const http = axios.create({ baseURL: '/api/v1/admin', withCredentials: true, timeout: 15000 })
http.interceptors.response.use(response => response, (error: unknown) => {
  if (!axios.isAxiosError(error)) throw new ApiError(0, 'NETWORK')
  const { response, config } = error
  const code = response?.data?.error?.code
  const timeout = error.code === 'ECONNABORTED' || error.code === 'ETIMEDOUT'
  throw new ApiError(response?.status ?? 0, typeof code === 'string' ? code : timeout ? 'TIMEOUT' : 'NETWORK',
    Number(response?.headers['retry-after']), ['post', 'patch', 'put'].includes(config?.method ?? ''))
})

export function csrf(cookies: string) {
  const parts = cookies.split(';').map(part => part.trim())
  for (const name of ['__Host-resto_admin_csrf=', 'resto_admin_csrf_dev=']) {
    const value = parts.find(part => part.startsWith(name))?.slice(name.length)
    if (value) return value
  }
}

export async function csrfHeaders(force = false) {
  if (force || !csrf(document.cookie)) await http.get('/auth/csrf')
  const token = csrf(document.cookie)
  if (!token) throw new ApiError(403, 'CSRF_FAILED')
  return { 'X-CSRF-Token': token }
}

export async function postAuth<T>(action: 'login' | 'refresh', body?: unknown) {
  return (await http.post<T>('/auth/' + action, body, {
    headers: await csrfHeaders(action === 'login'),
  })).data
}
