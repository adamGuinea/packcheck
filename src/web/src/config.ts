// Sign-in settings, read from the repo's .env at build time (WEB-2). Without them the app runs with sign-in off,
// which only works against a local API that also has sign-in off (AUTH-2).

export interface AuthConfig {
  /** The web app's own Entra registration (a single-page app). */
  clientId: string;
  tenantId: string;
  /** The API's scope, api://<API client id>/access_as_user. */
  apiScope: string;
}

function setting(value: string | undefined): string | undefined {
  const v = value?.trim();
  return v && !v.includes("<") ? v : undefined;
}

export function readAuthConfig(env: Record<string, string | undefined>): AuthConfig | null {
  const clientId = setting(env.VITE_ENTRA_WEB_CLIENT_ID);
  const tenantId = setting(env.VITE_ENTRA_TENANT_ID);
  const apiClientId = setting(env.VITE_ENTRA_API_CLIENT_ID);
  if (!clientId || !tenantId || !apiClientId) return null;
  return { clientId, tenantId, apiScope: `api://${apiClientId}/access_as_user` };
}

export const authConfig = readAuthConfig(import.meta.env as Record<string, string | undefined>);

/** Where API calls go: the dev server's proxy locally (WEB-3), or VITE_API_BASE when the API is elsewhere. */
export const apiBase = setting(import.meta.env.VITE_API_BASE as string | undefined) ?? "/api";
