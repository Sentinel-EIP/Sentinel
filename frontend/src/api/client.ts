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

// Une API bloquee ne doit pas laisser l'ecran attendre sans fin. Au-dessus du plus long
// calcul de l'API (cone de volatilite : 10 s).
const TIMEOUT_MS = 20_000;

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
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
  } catch {
    throw new ApiError(0, "offline", "API injoignable");
  }
  let readable = true;
  const data =
    res.status === 204
      ? null
      : await res.json().catch(() => {
          readable = false;
          return null;
        });
  if (!res.ok) {
    const error = data?.error ?? {};
    // 429 : reponse du proxy, sans le format d'erreur de l'API.
    const fallback = res.status === 429 ? "Trop de tentatives, reessayez dans une minute" : `Erreur ${res.status}`;
    throw new ApiError(res.status, error.code ?? "http_error", error.message ?? fallback);
  }
  // 200 avec une page HTML ou un corps coupe : ce n'est pas l'API qui a repondu.
  if (!readable) throw new ApiError(0, "invalid_response", "Reponse illisible, reessayez");
  return data as T;
}
