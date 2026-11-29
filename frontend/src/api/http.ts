import { API_BASE } from "../config";
import { getToken } from "./auth";

/** POST JSON to the backend with the user's Bearer token. Throws Error(detail) on non-2xx. */
export async function postJson<T>(path: string, body: unknown): Promise<T> {
  const token = getToken();
  const res = await fetch(`${API_BASE}${path}`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify(body),
  });
  if (!res.ok) {
    const err = (await res.json().catch(() => ({}))) as { detail?: string };
    if (res.status === 401) throw new Error("Please sign in again to use this feature.");
    throw new Error(err?.detail ?? `Request failed (status ${res.status})`);
  }
  return (await res.json()) as T;
}
