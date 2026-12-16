import { QueryClient, useQuery } from '@tanstack/react-query';
export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 30_000,
      retry: (count, error) =>
        count < 1 && !(error instanceof ApiError && error.status >= 400 && error.status < 500),
      refetchOnWindowFocus: true,
    },
    mutations: { retry: false },
  },
});
const TOKEN = 'punktir.session';
const previousToken = sessionStorage.getItem('byl.session');
if (previousToken) {
  if (!sessionStorage.getItem(TOKEN)) sessionStorage.setItem(TOKEN, previousToken);
  sessionStorage.removeItem('byl.session');
}
export const token = () => sessionStorage.getItem(TOKEN);
export const setToken = (value: string | null) => {
  if (value) sessionStorage.setItem(TOKEN, value);
  else sessionStorage.removeItem(TOKEN);
};
export const statusText = (message: string) =>
  message.replace(/([^.])\.$/u, '$1').replace(/([^\s.])\. (?=[А-ЯЁ])/gu, '$1 · ');
export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(statusText(message));
    this.status = status;
  }
}
export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers);
  const requestToken = token();
  if (requestToken) headers.set('Authorization', `Bearer ${requestToken}`);
  if (options.body && !(options.body instanceof FormData))
    headers.set('Content-Type', 'application/json');
  let response: Response;
  try {
    response = await fetch(`/api/v1${path}`, { ...options, headers });
  } catch (e) {
    if (e instanceof DOMException && e.name === 'AbortError') throw e;
    throw new ApiError('Нет связи с сервером — проверьте подключение и повторите попытку', 0);
  }
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    if (response.status === 401 && requestToken && token() === requestToken) {
      setToken(null);
      window.dispatchEvent(new Event('session-expired'));
    }
    const message =
      typeof data.detail === 'string'
        ? data.detail
        : Array.isArray(data.detail)
          ? data.detail.map((e: { msg: string }) => e.msg.replace('Value error, ', '')).join(' · ')
          : 'Не удалось выполнить действие — повторите попытку';
    throw new ApiError(message, response.status);
  }
  if (response.status === 204) return undefined as T;
  if (response.headers.get('content-type')?.startsWith('image/'))
    return (await response.blob()) as T;
  return response.json();
}
export const send = <T>(path: string, body: unknown, method = 'POST') =>
  api<T>(path, { method, body: JSON.stringify(body) });
export async function all<T>(path: string, limit = 500, signal?: AbortSignal): Promise<T[]> {
  const result: T[] = [];
  for (let offset = 0; ; offset += limit) {
    const page = await api<T[]>(
      `${path}${path.includes('?') ? '&' : '?'}limit=${limit}&offset=${offset}`,
      { signal },
    );
    result.push(...page);
    if (page.length < limit) return result;
  }
}
export const useApi = <T>(path: string, enabled = true) =>
  useQuery({ queryKey: [path], enabled, queryFn: ({ signal }) => api<T>(path, { signal }) });
export const useAll = <T>(path: string, limit = 500) =>
  useQuery({ queryKey: [path, 'all'], queryFn: ({ signal }) => all<T>(path, limit, signal) });
export const refresh = () => queryClient.invalidateQueries();
export const date = (value: string) =>
  new Date(value.length === 10 ? `${value}T12:00:00` : value).toLocaleDateString('ru-RU', {
    day: 'numeric',
    month: 'long',
    year: 'numeric',
  });
export const today = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
};
