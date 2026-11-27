import { describe, expect, it } from "vitest";
import { readAuthConfig } from "./config";

describe("readAuthConfig", () => {
  it("builds the API scope from the API's client id", () => {
    const c = readAuthConfig({
      VITE_ENTRA_WEB_CLIENT_ID: "web-id",
      VITE_ENTRA_TENANT_ID: "tenant-id",
      VITE_ENTRA_API_CLIENT_ID: "api-id",
    });
    expect(c).toEqual({ clientId: "web-id", tenantId: "tenant-id", apiScope: "api://api-id/access_as_user" });
  });

  it("is off when any setting is missing or still a placeholder", () => {
    expect(readAuthConfig({})).toBeNull();
    expect(
      readAuthConfig({ VITE_ENTRA_WEB_CLIENT_ID: "<web app client id>", VITE_ENTRA_TENANT_ID: "t", VITE_ENTRA_API_CLIENT_ID: "a" }),
    ).toBeNull();
  });
});
