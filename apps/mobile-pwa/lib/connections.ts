// Client for the Hub's /v1/connections endpoints (PWA "Conexiones" screen).
// Every call carries the paired device's token, like the rest of the gateway.

export type ConnStatus = "never" | "signed_in" | "signed_out" | "unknown" | "waiting";

export interface CatalogItem {
  id: string;
  name: string;
  category: string;
  needs_base_url: boolean;
  host: string;
}

export interface Connection {
  id: string;
  service: string;
  label: string;
  host: string;
  status: ConnStatus;
  checked_at: string;
}

export class UnauthorizedError extends Error {}

async function call<T>(token: string, path: string, init: RequestInit = {}): Promise<T> {
  const resp = await fetch(`/v1/connections${path}`, {
    ...init,
    headers: {
      Authorization: `Bearer ${token}`,
      ...(init.body ? { "Content-Type": "application/json" } : {}),
    },
  });
  if (resp.status === 401) throw new UnauthorizedError("El Hub no reconoce este dispositivo.");
  if (!resp.ok) {
    let detail = `El Hub respondió ${resp.status}.`;
    try {
      const body = (await resp.json()) as { detail?: unknown };
      if (typeof body.detail === "string") detail = body.detail;
    } catch {
      // keep the generic message
    }
    throw new Error(detail);
  }
  return (resp.status === 204 ? undefined : await resp.json()) as T;
}

export function listConnections(
  token: string,
): Promise<{ catalog: CatalogItem[]; connections: Connection[] }> {
  return call(token, "");
}

export function addConnection(
  token: string,
  service: string,
  label: string,
  baseUrl: string,
): Promise<Connection> {
  return call(token, "", {
    method: "POST",
    body: JSON.stringify({ service, label, base_url: baseUrl }),
  });
}

export function removeConnection(token: string, id: string): Promise<void> {
  return call(token, `/${encodeURIComponent(id)}`, { method: "DELETE" });
}

export function checkConnection(token: string, id: string): Promise<Connection> {
  return call(token, `/${encodeURIComponent(id)}/check`, { method: "POST" });
}

export function startSignIn(token: string, id: string): Promise<Connection> {
  return call(token, `/${encodeURIComponent(id)}/sign-in`, { method: "POST" });
}
