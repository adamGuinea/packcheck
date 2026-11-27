import { apiToken } from "./auth";
import { apiBase } from "./config";

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

type TokenSource = () => Promise<string | null>;

/** Calls the API with the signed-in user's bearer token (when sign-in is on), and parses the JSON reply. */
export async function apiFetch<T>(path: string, init: RequestInit = {}, token: TokenSource = apiToken): Promise<T> {
  const headers = new Headers(init.headers);
  const bearer = await token();
  if (bearer) headers.set("Authorization", `Bearer ${bearer}`);
  if (init.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");

  const response = await fetch(`${apiBase}${path}`, { ...init, headers });
  if (!response.ok) {
    let detail = response.statusText;
    try {
      const problem = (await response.json()) as { detail?: string; title?: string };
      detail = problem.detail ?? problem.title ?? detail;
    } catch {
      // not JSON: keep the status text
    }
    throw new ApiError(response.status, detail || `HTTP ${response.status}`);
  }
  return (await response.json()) as T;
}

/** Fetches a file from the API with the bearer token, as a Blob (for the document viewer, #22). */
export async function apiBlob(path: string, token: TokenSource = apiToken): Promise<Blob> {
  const headers = new Headers();
  const bearer = await token();
  if (bearer) headers.set("Authorization", `Bearer ${bearer}`);
  const response = await fetch(`${apiBase}${path}`, { headers });
  if (!response.ok) throw new ApiError(response.status, response.statusText || `HTTP ${response.status}`);
  return response.blob();
}
