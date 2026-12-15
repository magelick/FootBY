export type User = {
  id: string;
  first_name: string;
  last_name: string;
  email: string;
  status: string;
  roles: Role[];
  role_context?: Role | null;
};
export type Role = "coach" | "parent";
export class ApiError extends Error {
  constructor(
    public status: number,
    public fields: Record<string, string[]> = {},
    public retryAfter: string | null = null,
  ) {
    super(
      messages[status] ?? "Не удалось выполнить запрос. Повторите попытку.",
    );
  }
}
const messages: Record<number, string> = {
  0: "Нет соединения с сервером. Проверьте подключение.",
  401: "Сессия завершена. Войдите снова.",
  403: "Доступ недоступен или отозван.",
  404: "Объект не найден или больше недоступен.",
  409: "Данные изменились. Обновите страницу и повторите действие.",
  429: "Слишком много запросов. Попробуйте позже.",
};
let csrf: string | undefined;
export const forgetCsrf = () => {
  csrf = undefined;
};
export async function api<T>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const method = options.method ?? "GET";
  if (method !== "GET" && !navigator.onLine) throw new ApiError(0);
  if (method !== "GET" && !csrf) {
    const data = await api<{
      csrfToken: string;
    }>("auth/csrf");
    csrf = data.csrfToken;
  }
  let response: Response;
  try {
    response = await fetch("/api/v1/" + path, {
      ...options,
      credentials: "same-origin",
      cache: "no-store",
      headers: {
        ...(options.body && !(options.body instanceof window.FormData)
          ? { "Content-Type": "application/json" }
          : {}),
        ...(method !== "GET" ? { "X-CSRFToken": csrf! } : {}),
        ...options.headers,
      },
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError")
      throw error;
    throw new ApiError(0);
  }
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    if ([401, 403].includes(response.status)) forgetCsrf();
    throw new ApiError(
      response.status,
      data.field_errors ?? data,
      response.headers.get("Retry-After"),
    );
  }
  return response.status === 204
    ? (undefined as T)
    : await response.json().catch(() => {
        throw new ApiError(500);
      });
}
