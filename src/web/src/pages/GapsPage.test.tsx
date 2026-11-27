import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../api";
import { exportName, type GapItem, type GapReport, GapsPage, type Principal, visibleItems } from "./GapsPage";

const apiFetch = vi.fn();
const apiBlob = vi.fn();
vi.mock("../api", async (original) => ({
  ...(await original<typeof import("../api")>()),
  apiFetch: (...a: unknown[]) => apiFetch(...a),
  apiBlob: (...a: unknown[]) => apiBlob(...a),
}));
vi.mock("../viewer/DocumentViewer", () => ({
  DocumentViewer: ({ target }: { target: { file: string; page: number | null } }) => (
    <div role="dialog">viewing {target.file} at {String(target.page)}</div>
  ),
}));

const PRINCIPAL: Principal = {
  id: "qh-hs-gui-001",
  title: "HS-GUI-0001",
  publisher: "Queensland Hydro",
  requirements: 3,
  lastCheckedAt: "2027-01-31T08:00:00Z",
  lastSummary: null,
};

function item(id: string, status: string, extra: Partial<GapItem> = {}): GapItem {
  return {
    id,
    requirement: `Requirement ${id}`,
    category: "Other",
    condition: null,
    principalPage: 1,
    status,
    applies: "yes",
    reason: `Reason ${id}`,
    citations: [],
    packFindings: [],
    error: null,
    ...extra,
  };
}

const REPORT: GapReport = {
  document: "qh-hs-gui-001",
  title: "HS-GUI-0001",
  publisher: "Queensland Hydro",
  supplier: "Isaac Valley Hydraulics Pty Ltd",
  checkDate: "2027-02-01",
  checkedAt: "2027-01-31T08:00:00Z",
  summary: { requirements: 3, byStatus: { Met: 1, Expired: 1, Missing: 1 }, byApplies: { yes: 3 } },
  items: [
    item("QH-001", "Expired", {
      packFindings: ["P-001"],
      citations: [
        {
          file: "COC Public Liability 26-27.pdf",
          documentNumber: null,
          title: null,
          revision: null,
          superseded: false,
          page: 1,
          sheet: null,
          section: null,
          quote: "18/01/2027",
          quoteVerified: true,
        },
      ],
    }),
    item("QH-009", "Met"),
    item("QH-038", "Missing", { applies: "unclear", condition: "If the business operates heavy vehicles" }),
  ],
  packFindings: [
    {
      finding: { id: "P-001", check: "expiry", category: "Insurance – public liability", status: "Expired", reason: "Public liability expired on 18/01/2027.", file: "COC Public Liability 26-27.pdf", page: 1, sheet: null, section: null, quote: "18/01/2027" },
      requirementIds: ["QH-001"],
      outsideRequirements: false,
    },
    {
      finding: { id: "P-013", check: "review", category: "Emergency preparedness", status: "Partial", reason: "The emergency procedure was due for review on 14/10/2026.", file: "Emergency Response.docx", page: null, sheet: null, section: "Document control", quote: "Next review" },
      requirementIds: [],
      outsideRequirements: true,
    },
  ],
};

function routes(handlers: Record<string, (init?: RequestInit) => unknown>) {
  apiFetch.mockImplementation(async (path: string, init?: RequestInit) => {
    const key = Object.keys(handlers).find((k) => path === k || (k.endsWith("*") && path.startsWith(k.slice(0, -1))));
    if (!key) throw new Error(`unexpected ${path}`);
    return handlers[key](init);
  });
}

function show() {
  return render(
    <MemoryRouter initialEntries={["/gaps"]}>
      <GapsPage />
    </MemoryRouter>,
  );
}

beforeEach(() => vi.spyOn(window, "confirm").mockReturnValue(true));
afterEach(() => {
  cleanup();
  apiFetch.mockReset();
  apiBlob.mockReset();
  vi.restoreAllMocks();
  vi.useRealTimers();
});

describe("GapsPage", () => {
  it("opens on the latest saved check, gaps first, with the outside-the-requirements list", async () => {
    routes({ "/principals": () => [PRINCIPAL], "/gaps/reports/qh-hs-gui-001": () => REPORT });
    show();
    expect(await screen.findByText("Requirement QH-001")).toBeTruthy();
    const rows = screen.getAllByRole("row").slice(1);
    expect(rows.map((r) => within(r).getAllByRole("cell")[1].textContent)).toEqual(["Missingmay not apply", "Expired", "Met"]);
    expect(screen.getByText("Applies if the business operates heavy vehicles")).toBeTruthy();
    const outside = screen.getByRole("heading", { name: "Outside the principal's requirements" }).parentElement!;
    expect(within(outside).getByText(/emergency procedure was due for review/)).toBeTruthy();
    expect(screen.getByText(/as at the check date 1 February 2027, for Isaac Valley Hydraulics Pty Ltd/)).toBeTruthy();
  });

  it("filters by status", async () => {
    routes({ "/principals": () => [PRINCIPAL], "/gaps/reports/qh-hs-gui-001": () => REPORT });
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Expired 1" }));
    expect(screen.getAllByRole("row")).toHaveLength(2);
    expect(screen.getByText("Requirement QH-001")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "All 3" }));
    expect(screen.getAllByRole("row")).toHaveLength(4);
  });

  it("opens evidence and the pack problems a requirement used in the viewer", async () => {
    routes({ "/principals": () => [PRINCIPAL], "/gaps/reports/qh-hs-gui-001": () => REPORT });
    show();
    const row = (await screen.findByText("Requirement QH-001")).closest("tr")!;
    fireEvent.click(within(row).getByRole("button", { name: "COC Public Liability 26-27.pdf" }));
    expect(screen.getByRole("dialog").textContent).toBe("viewing COC Public Liability 26-27.pdf at 1");
  });

  it("downloads the report as CSV or PDF with the API's file name", async () => {
    routes({ "/principals": () => [PRINCIPAL], "/gaps/reports/qh-hs-gui-001": () => REPORT });
    apiBlob.mockResolvedValue(new Blob(["x"]));
    URL.createObjectURL = vi.fn(() => "blob:export");
    URL.revokeObjectURL = vi.fn();
    const clicked: string[] = [];
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
      clicked.push(this.download);
    });
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Download PDF" }));
    await screen.findByRole("button", { name: "Download PDF" });
    await vi.waitFor(() => expect(clicked).toEqual(["packcheck-gaps-qh-hs-gui-001-2027-02-01.pdf"]));
    expect(apiBlob).toHaveBeenCalledWith("/gaps/reports/qh-hs-gui-001/export.pdf");
  });

  it("says when nothing has been checked yet", async () => {
    routes({
      "/principals": () => [PRINCIPAL],
      "/gaps/reports/qh-hs-gui-001": () => {
        throw new ApiError(404, "No saved check");
      },
    });
    show();
    expect(await screen.findByText("No check has been saved for this principal yet.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Run the check" })).toBeTruthy();
  });

  it("runs a check in the background, shows progress, then loads the new report", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let polls = 0;
    let reportCalls = 0;
    routes({
      "/principals": () => [PRINCIPAL],
      "/gaps/reports/qh-hs-gui-001": () => {
        reportCalls += 1;
        if (reportCalls === 1) throw new ApiError(404, "none yet");
        return REPORT;
      },
      "/gaps/runs": (init) => {
        expect(init?.method).toBe("POST");
        expect(init?.body).toBe(JSON.stringify({ document: "qh-hs-gui-001" }));
        return { id: "run1", status: "running", done: 0, total: 3, error: null };
      },
      "/gaps/runs/run1": () => {
        polls += 1;
        return polls < 2
          ? { id: "run1", status: "running", done: 2, total: 3, error: null }
          : { id: "run1", status: "finished", done: 3, total: 3, error: null };
      },
    });
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Run the check" }));
    expect(window.confirm).toHaveBeenCalled();
    expect(await screen.findByText(/0 of 3 requirements checked/)).toBeTruthy();
    await act(async () => vi.advanceTimersByTimeAsync(3100));
    expect(await screen.findByText(/2 of 3 requirements checked/)).toBeTruthy();
    await act(async () => vi.advanceTimersByTimeAsync(3100));
    expect(await screen.findByText("Requirement QH-001")).toBeTruthy();
    expect(polls).toBe(2);
  });
});

describe("lowerFirst", () => {
  it("lets a condition read on from 'Applies'", async () => {
    const { lowerFirst } = await import("./GapsPage");
    expect(lowerFirst("When verifying isolation devices")).toBe("when verifying isolation devices");
  });
});

describe("exportName", () => {
  it("matches the API's file name", () => {
    expect(exportName({ document: "qh-hs-gui-001", checkDate: "2027-02-01" }, "csv")).toBe("packcheck-gaps-qh-hs-gui-001-2027-02-01.csv");
  });
});

describe("visibleItems", () => {
  it("puts gaps first and keeps the requirements' order within a status", () => {
    const items = [item("A", "Met"), item("B", "Partial"), item("C", "Missing"), item("D", "Partial")];
    expect(visibleItems(items, null).map((i) => i.id)).toEqual(["C", "B", "D", "A"]);
    expect(visibleItems(items, "Partial").map((i) => i.id)).toEqual(["B", "D"]);
  });
});
