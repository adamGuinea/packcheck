import { useIsAuthenticated, useMsal } from "@azure/msal-react";
import { NavLink, Outlet } from "react-router-dom";
import { SCREENS } from "./App";
import { loginRequest } from "./auth";
import { authConfig } from "./config";

/** The frame every screen sits in: name, navigation, and who's signed in. */
export function Layout() {
  return (
    <div className="app">
      <header className="top">
        <span className="brand">PackCheck</span>
        <nav aria-label="Screens">
          {SCREENS.map((s) => (
            <NavLink key={s.path} to={s.path} className={({ isActive }) => (isActive ? "active" : undefined)}>
              {s.label}
            </NavLink>
          ))}
        </nav>
        {authConfig ? <Account /> : <span className="badge">Sign-in off (local)</span>}
      </header>
      <main>{authConfig ? <SignedIn /> : <Outlet />}</main>
    </div>
  );
}

function Account() {
  const { instance, accounts } = useMsal();
  const signedIn = useIsAuthenticated();
  if (!signedIn) {
    return (
      <button type="button" onClick={() => void instance.loginRedirect(loginRequest(authConfig!))}>
        Sign in
      </button>
    );
  }
  return (
    <span className="account">
      {accounts[0]?.name ?? accounts[0]?.username}
      <button type="button" onClick={() => void instance.logoutRedirect()}>
        Sign out
      </button>
    </span>
  );
}

/** With sign-in on, screens show only once someone has signed in. */
function SignedIn() {
  const { instance } = useMsal();
  const signedIn = useIsAuthenticated();
  if (signedIn) return <Outlet />;
  return (
    <section className="panel">
      <h1>Sign in to PackCheck</h1>
      <p>PackCheck checks a supplier's compliance pack against a principal contractor's requirements. Sign in with your organisation account to continue.</p>
      <button type="button" onClick={() => void instance.loginRedirect(loginRequest(authConfig!))}>
        Sign in
      </button>
    </section>
  );
}
