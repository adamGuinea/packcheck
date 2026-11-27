import { EventType } from "@azure/msal-browser";
import { MsalProvider } from "@azure/msal-react";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { App } from "./App";
import { msal } from "./auth";
import "./styles.css";

async function start() {
  const root = createRoot(document.getElementById("root")!);
  const app = (
    <BrowserRouter>
      <App />
    </BrowserRouter>
  );

  if (!msal) {
    root.render(<StrictMode>{app}</StrictMode>);
    return;
  }

  // Finish a sign-in redirect if this page load is the return from Entra, and remember who signed in.
  await msal.initialize();
  const result = await msal.handleRedirectPromise();
  if (result?.account) msal.setActiveAccount(result.account);
  msal.addEventCallback((event) => {
    if (event.eventType === EventType.LOGIN_SUCCESS && event.payload && "account" in event.payload) {
      msal!.setActiveAccount(event.payload.account ?? null);
    }
  });

  root.render(
    <StrictMode>
      <MsalProvider instance={msal}>{app}</MsalProvider>
    </StrictMode>,
  );
}

void start();
