// Client HTTP de l'API. Toute erreur devient une ApiError portant le format
// d'erreur du backend : {"error": {"code", "message"}}.
// La session est un cookie httpOnly pose par l'API : le navigateur l'envoie
// tout seul (credentials: "include"), le JavaScript ne le voit jamais.
export const API_URL: string = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

interface RequestOptions {
  method?: "GET" | "POST";
  body?: unknown;
}

export async function apiFetch<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = {};
  if (options.body !== undefined) headers["Content-Type"] = "application/json";

  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, {
      method: options.method ?? "GET",
      headers,
      credentials: "include",
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
    });
  } catch {
    throw new ApiError(0, "offline", "API injoignable");
  }
  const data = res.status === 204 ? null : await res.json().catch(() => null);
  if (!res.ok) {
    const error = data?.error ?? {};
    // 429 : reponse du proxy, sans le format d'erreur de l'API.
    const fallback = res.status === 429 ? "Trop de tentatives, reessayez dans une minute" : `Erreur ${res.status}`;
    throw new ApiError(res.status, error.code ?? "http_error", error.message ?? fallback);
  }
  return data as T;
}
