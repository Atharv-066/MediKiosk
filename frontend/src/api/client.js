// Single place for the API base URL, token storage and authenticated fetch.

export const API = import.meta.env?.VITE_API_URL || "http://127.0.0.1:8000";

const TOKEN_KEY = "medikiosk_access_token";
const IDENTITY_KEY = "medikiosk_identity";

export function getAccessToken() {
  return localStorage.getItem(TOKEN_KEY);
}

export function saveSession(accessToken, identity) {
  localStorage.setItem(TOKEN_KEY, accessToken);
  localStorage.setItem(IDENTITY_KEY, JSON.stringify(identity));
}

export function clearSession() {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(IDENTITY_KEY);
}

export async function apiFetch(url, options = {}) {
  const headers = new Headers(options.headers || {});
  const token = getAccessToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  return window.fetch(url, { ...options, headers });
}

// ---------------------------------------------------------------------------
// JSON helper used by the portal screens. Always resolves to data or throws an
// Error whose message is safe to show (the backend never returns raw exceptions).
// ---------------------------------------------------------------------------
export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

export async function api(path, { method = "GET", body, headers = {} } = {}) {
  const options = { method, headers: { ...headers } };
  if (body !== undefined && !(body instanceof FormData)) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  } else if (body instanceof FormData) {
    options.body = body;
  }
  let response;
  try {
    response = await apiFetch(`${API}${path}`, options);
  } catch {
    throw new ApiError("Cannot reach the MediKiosk server. Check that the backend is running.", 0);
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = typeof data.detail === "string" ? data.detail : "The request could not be completed.";
    throw new ApiError(detail, response.status);
  }
  return data;
}

export async function demoLogin(role, identifier, pin) {
  const data = await api("/api/v1/auth/demo-login", { method: "POST", body: { role, identifier, pin: pin || null } });
  saveSession(data.access_token, data.identity);
  return data.identity;
}

export function signOutQuietly() {
  return api("/api/v1/auth/logout", { method: "POST" }).catch(() => {}).finally(clearSession);
}
