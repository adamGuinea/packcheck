import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";

afterEach(cleanup);

describe("the app frame (sign-in off)", () => {
  it("shows every screen in the navigation, and the Pack screen first", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status: 500 })));
    render(
      <MemoryRouter initialEntries={["/"]}>
        <App />
      </MemoryRouter>,
    );
    const nav = screen.getByRole("navigation", { name: "Screens" });
    expect([...nav.querySelectorAll("a")].map((a) => a.textContent)).toEqual(["Pack", "Ask", "Gap matrix", "Expiries", "Results"]);
    expect(screen.getByRole("heading", { name: "Pack" })).toBeTruthy();
    expect(screen.getByText("Sign-in off (local)")).toBeTruthy();
    vi.unstubAllGlobals();
  });
});
