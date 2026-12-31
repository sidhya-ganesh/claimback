const API = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

/** Calls the ClaimBack API as the signed-in seller. Throws with the API's message if it fails. */
export async function apiFetch(
  path: string,
  getToken: () => Promise<string | null>,
  options: RequestInit = {}
) {
  const token = await getToken();
  const res = await fetch(`${API}${path}`, {
    ...options,
    headers: { ...options.headers, Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
  });
  const body = await res.json();
    if (!res.ok) throw new Error(body.detail ?? body.error ?? `Request failed (${res.status})`);
  return body;
}