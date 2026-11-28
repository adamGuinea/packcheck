import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../api";
import {
  daysLeftText,
  type ExpiryItem,
  type ExpiryRegister,
  ExpiriesPage,
  itemCitation,
  longDate,
  matches,
  otherSources,
} from "./ExpiriesPage";

const apiFetch = vi.fn();
vi.mock("../api", async (original) => ({
  ...(await original<typeof import("../api")>()),
  apiFetch: (...a: unknown[]) => apiFetch(...a),
}));
vi.mock("../viewer/DocumentViewer", async (original) => ({
  ...(await original<typeof import("../viewer/DocumentViewer")>()),
  DocumentViewer: ({ target }: { target: { file: string; page: number | null; sheet: string | null } }) => (
    <div role="dialog">
      viewing {target.file} at {String(target.page)} {String(target.sheet)}
    </div>
  ),
}));

function item(what: string, due: string, daysLeft: number, status: string, extra: Partial<ExpiryItem> = {}): ExpiryItem {
  return {
    what,
    holder: "Josh Albrecht (W03)",
    kind: "training",
    dateType: "expires",
    date: due,
    due,
    derived: false,
    rule: null,
    status,
    daysLeft,
    replacedBy: null,
    quote: `W03 | Josh Albrecht | ${due}`,
    column: "First aid HLTAID011",
    sources: [{ file: "Training Matrix 2026 (current).xlsx", page: 1, sheet: "Matrix" }],
    file: "Training Matrix 2026 (current).xlsx",
    documentNumber: "IVH-HSE-REG-001",
    page: 1,
    sheet: "Matrix",
    section: "Matrix",
    ...extra,
  };
}

const CRANE = item("Next annual inspection", "2026-05-20", -257, "expired", {
  holder: "Crane truck SMP-301 (PL-11)",
  kind: "inspection",
  dateType: "due",
  quote: "Next annual inspection due | 20/05/2026",
  column: "Details",
  file: "crane truck annual inspection 2026.pdf",
  documentNumber: "IVH-PLT-CERT-012",
  sheet: null,
  section: "Annual Inspection Certificate",
  sources: [
    { file: "crane truck annual inspection 2026.pdf", page: 1, sheet: null },
    { file: "IMG_20250521_073010.jpg", page: 1, sheet: null },
  ],
});

function register(checkDate: string, items: ExpiryItem[]): ExpiryRegister {
  return {
    checkDate,
    expiringDays: 60,
    model: "grok-4.7",
    builtAt: "2026-11-27T06:05:02+00:00",
    summary: {
      items: items.length,
      expired: items.filter((i) => i.status === "expired").length,
      expiring: items.filter((i) => i.status === "expiring").length,
      current: items.filter((i) => i.status === "current").length,
      expiredNotReplaced: 0,
      derived: 0,
    },
    items,
  };
}

const REGISTER = register("2027-02-01", [
  CRANE,
  item("First aid HLTAID011", "2026-11-12", -81, "expired", { replacedBy: "2029-11-12" }),
  item("Working at heights", "2027-02-20", 19, "expiring"),
  item("Confined space", "2027-03-25", 52, "expiring"),
  item("Forklift licence", "2027-04-20", 78, "current", { kind: "licence" }),
  item("Isolation", "2028-04-20", 444, "current"),
  item("Calibration", "2028-05-01", 455, "current", { kind: "calibration" }),
]);

function show(path = "/expiries") {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <ExpiriesPage />
    </MemoryRouter>,
  );
}

afterEach(() => {
  cleanup();
  apiFetch.mockReset();
});

const whats = () => screen.getAllByRole("row").slice(1).map((r) => within(r).getAllByRole("cell")[0].textContent);

describe("ExpiriesPage", () => {
  it("shows the register soonest first with holder, date, days left and source", async () => {
    apiFetch.mockResolvedValue(REGISTER);
    show();
    expect(await screen.findByText("Next annual inspection")).toBeTruthy();
    expect(apiFetch).toHaveBeenCalledWith("/expiries");
    const crane = screen.getByText("Next annual inspection").closest("tr")!;
    expect(within(crane).getByText("Crane truck SMP-301 (PL-11)")).toBeTruthy();
    expect(within(crane).getByText("20 May 2026")).toBeTruthy();
    expect(within(crane).getByText("Expired")).toBeTruthy();
    expect(within(crane).getByText("257 days ago")).toBeTruthy();
    expect(within(crane).getByRole("button", { name: /crane truck annual inspection 2026\.pdf.*p\. 1/ })).toBeTruthy();
    const aid = screen.getByText("First aid HLTAID011").closest("tr")!;
    expect(within(aid).getByText("Renewed: in date to 12 November 2029")).toBeTruthy();
    expect(within(aid).getByRole("button", { name: /Training Matrix 2026 \(current\)\.xlsx.*sheet Matrix/ })).toBeTruthy();
    expect(screen.getByText(/As at 1 February 2027: 2 expired, 2 due within 60 days, 3 current/)).toBeTruthy();
  });

  it("filters to expired and to what falls due within 30, 60 or 90 days", async () => {
    apiFetch.mockResolvedValue(REGISTER);
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Expired 2" }));
    expect(whats()).toEqual(["InspectionNext annual inspection", "TrainingFirst aid HLTAID011"]);
    fireEvent.click(screen.getByRole("button", { name: "Within 30 days 1" }));
    expect(whats()).toEqual(["TrainingWorking at heights"]);
    fireEvent.click(screen.getByRole("button", { name: "Within 60 days 2" }));
    expect(whats()).toHaveLength(2);
    fireEvent.click(screen.getByRole("button", { name: "Within 90 days 3" }));
    expect(whats()).toEqual(["TrainingWorking at heights", "TrainingConfined space", "LicenceForklift licence"]);
    fireEvent.click(screen.getByRole("button", { name: "All 7" }));
    expect(whats()).toHaveLength(7);
    expect(whats()[6]).toBe("Calibration"); // no "Calibration" type label repeating the name
  });

  it("asks the API for another check date and can go back to the pack's", async () => {
    apiFetch.mockImplementation(async (path: string) =>
      path === "/expiries" ? REGISTER : register("2027-06-01", [item("Working at heights", "2027-02-20", -101, "expired")]),
    );
    show();
    const picker = (await screen.findByLabelText("Check date")) as HTMLInputElement;
    expect(picker.value).toBe("2027-02-01");
    fireEvent.change(picker, { target: { value: "2027-06-01" } });
    expect(await screen.findByText("101 days ago")).toBeTruthy();
    expect(apiFetch).toHaveBeenLastCalledWith("/expiries?checkDate=2027-06-01");
    expect(picker.value).toBe("2027-06-01");
    fireEvent.click(screen.getByRole("button", { name: "Back to the pack's check date" }));
    expect(await screen.findByText("Next annual inspection")).toBeTruthy();
    expect(apiFetch).toHaveBeenLastCalledWith("/expiries");
  });

  it("opens the source at its page, and the other documents with the same date", async () => {
    apiFetch.mockResolvedValue(REGISTER);
    show();
    const crane = (await screen.findByText("Next annual inspection")).closest("tr")!;
    fireEvent.click(within(crane).getByRole("button", { name: /crane truck annual inspection 2026\.pdf/ }));
    fireEvent.click(within(crane).getByRole("button", { name: "Open the document at page 1" }));
    expect(screen.getByRole("dialog").textContent).toBe("viewing crane truck annual inspection 2026.pdf at 1 null");
    fireEvent.click(within(crane).getByRole("button", { name: "IMG_20250521_073010.jpg" }));
    expect(screen.getByRole("dialog").textContent).toBe("viewing IMG_20250521_073010.jpg at 1 null");
  });

  it("says how to build the register when there isn't one", async () => {
    apiFetch.mockRejectedValue(new ApiError(404, "The expiry register hasn't been built. Run: uv run python -m expiries"));
    show();
    expect(await screen.findByText(/uv run python -m expiries/)).toBeTruthy();
  });
});

describe("helpers", () => {
  it("counts the windows from the check date, today included, expired items left out", () => {
    expect([-1, 0, 30, 31].map((d) => matches({ daysLeft: d }, "30"))).toEqual([false, true, true, false]);
    expect(matches({ daysLeft: -1 }, "expired")).toBe(true);
    expect(matches({ daysLeft: 0 }, "expired")).toBe(false);
  });

  it("writes days left and dates plainly", () => {
    expect([-81, -1, 0, 1, 19].map(daysLeftText)).toEqual(["81 days ago", "1 day ago", "Today", "1 day", "19 days"]);
    expect(longDate("2027-02-01")).toBe("1 February 2027");
  });

  it("cites Excel by sheet, not page, and doesn't repeat the main source", () => {
    expect(itemCitation(REGISTER.items[1]).page).toBeNull();
    expect(itemCitation(CRANE).page).toBe(1);
    expect(otherSources(CRANE).map((t) => t.file)).toEqual(["IMG_20250521_073010.jpg"]);
    expect(otherSources(REGISTER.items[1])).toEqual([]);
  });
});
