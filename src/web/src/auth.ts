import { type AccountInfo, InteractionRequiredAuthError, PublicClientApplication } from "@azure/msal-browser";
import { type AuthConfig, authConfig } from "./config";

// MSAL signs the user in with Entra ID in the browser (authorisation code flow with PKCE, no secret) and gets
// access tokens for the API's scope (AUTH-1).
export function createMsal(config: AuthConfig): PublicClientApplication {
  return new PublicClientApplication({
    auth: {
      clientId: config.clientId,
      authority: `https://login.microsoftonline.com/${config.tenantId}`,
      redirectUri: window.location.origin,
      postLogoutRedirectUri: window.location.origin,
    },
    cache: { cacheLocation: "sessionStorage" },
  });
}

export const msal = authConfig ? createMsal(authConfig) : null;

export function loginRequest(config: AuthConfig) {
  return { scopes: [config.apiScope] };
}

/**
 * A token for the API, from MSAL's cache when it can, otherwise by sending the user to sign in again.
 * Returns null when sign-in is off.
 */
export async function apiToken(): Promise<string | null> {
  if (!msal || !authConfig) return null;
  const account: AccountInfo | null = msal.getActiveAccount() ?? msal.getAllAccounts()[0] ?? null;
  if (!account) {
    await msal.loginRedirect(loginRequest(authConfig));
    return null;
  }
  try {
    const result = await msal.acquireTokenSilent({ ...loginRequest(authConfig), account });
    return result.accessToken;
  } catch (e) {
    if (e instanceof InteractionRequiredAuthError) {
      await msal.acquireTokenRedirect({ ...loginRequest(authConfig), account });
      return null;
    }
    throw e;
  }
}
