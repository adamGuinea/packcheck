import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../api";
import { citationPlace, groupCitations, viewerTarget } from "../citations";
import { AskPage, type AskResponse } from "./AskPage";

const apiFetch = vi.fn();
vi.mock("../viewer/DocumentViewer", () => ({
  DocumentViewer: ({ target }: { target: { file: string; page: number | null } }) => (
    <div role="dialog">viewing {target.file} at {target.page}</div>
  ),
}));
vi.mock("../api", async (original) => ({ ...(await original<typeof import("../api")>()), apiFetch: (...a: unknown[]) => apiFetch(...a) }));

afterEach(() => {
  cleanup();
  apiFetch.mockReset();
});

const FOUND: AskResponse = {
  question: "Is our public liability insurance current?",
  found: true,
  answer: "No. It expired on 18/01/2027, before the check date.",
  checkDate: "2027-02-01",
  citations: [
    {
      file: "COC Public Liability 26-27.pdf",
      documentNumber: "SAMPLE-PL-2026-00417",
      title: "Certificate of Currency",
      revision: null,
      superseded: false,
      page: 1,
      sheet: null,
      section: null,
      quote: "4:00 pm 18/01/2026 to 4:00 pm 18/01/2027",
      quoteVerified: true,
    },
    {
      file: "Safety Management Plan 2024.docx",
      documentNumber: "IVH-HSE-PLN-001",
      title: "Safety Management Plan",
      revision: "A",
      superseded: true,
      page: null,
      sheet: null,
      section: "Safety Management Plan > 2 Scope",
      quote: "made-up words",
      quoteVerified: false,
    },
  ],
};

function askWith(text: string) {
  render(<AskPage />);
  fireEvent.change(screen.getByLabelText("Question"), { target: { value: text } });
  fireEvent.click(screen.getByRole("button", { name: "Ask" }));
}

describe("AskPage", () => {
  it("posts the question and shows the answer with a chip per citation", async () => {
    apiFetch.mockResolvedValue(FOUND);
    askWith("  Is our public liability insurance current? ");
    expect(await screen.findByText(FOUND.answer)).toBeTruthy();
    expect(apiFetch).toHaveBeenCalledWith("/ask", {
      method: "POST",
      body: JSON.stringify({ question: "Is our public liability insurance current?" }),
    });
    const chips = screen.getAllByRole("button", { expanded: false });
    expect(chips.map((c) => c.textContent)).toEqual([
      "COC Public Liability 26-27.pdf · p. 1",
      "Safety Management Plan 2024.docx · 2 Scopesupersededquote not found",
    ]);
    expect(screen.getByText(/1 February 2027/)).toBeTruthy();
  });

  it("opens a chip to show the quote and the document", async () => {
    apiFetch.mockResolvedValue(FOUND);
    askWith("q");
    fireEvent.click(await screen.findByRole("button", { name: /COC Public Liability/ }));
    expect(screen.getByText("“4:00 pm 18/01/2026 to 4:00 pm 18/01/2027”")).toBeTruthy();
    expect(screen.getByText("SAMPLE-PL-2026-00417 · Certificate of Currency")).toBeTruthy();
  });

  it("opens the cited document at its page from the chip", async () => {
    apiFetch.mockResolvedValue(FOUND);
    askWith("q");
    fireEvent.click(await screen.findByRole("button", { name: /COC Public Liability/ }));
    fireEvent.click(screen.getByRole("button", { name: "Open the document at page 1" }));
    expect(screen.getByRole("dialog").textContent).toBe("viewing COC Public Liability 26-27.pdf at 1");
  });

  it("shows 'not found' plainly, with no citations", async () => {
    apiFetch.mockResolvedValue({ ...FOUND, found: false, answer: "Not found in this pack.", citations: [] });
    askWith("What is the CEO's shoe size?");
    expect(await screen.findByText("Not found in this pack.")).toBeTruthy();
    expect(screen.queryByRole("list", { name: "Citations" })).toBeNull();
  });

  it("explains an unusable model reply", async () => {
    apiFetch.mockRejectedValue(new ApiError(502, "The model's reply wasn't the JSON asked for"));
    askWith("q");
    await waitFor(() => expect(screen.getByRole("alert").textContent).toMatch(/couldn't be used/));
  });

  it("doesn't ask an empty question", () => {
    render(<AskPage />);
    expect((screen.getByRole("button", { name: "Ask" }) as HTMLButtonElement).disabled).toBe(true);
  });
});

describe("groupCitations", () => {
  it("puts quotes from the same place in one group, in order", () => {
    const [a, b] = FOUND.citations;
    const again = { ...a, quote: "Limits $20,000,000" };
    const groups = groupCitations([a, b, again]);
    expect(groups.map((g) => [g.first.file, g.citations.length])).toEqual([
      ["COC Public Liability 26-27.pdf", 2],
      ["Safety Management Plan 2024.docx", 1],
    ]);
  });
});

describe("viewerTarget", () => {
  it("opens at the group's place with all its quotes", () => {
    const [a] = FOUND.citations;
    const [group] = groupCitations([a, { ...a, quote: "second" }]);
    expect(viewerTarget(group)).toEqual({ file: a.file, page: 1, sheet: null, section: null, quotes: [a.quote, "second"] });
  });
});

describe("citationPlace", () => {
  it("cites PDFs by page, Excel by sheet and Word by the last part of the section", () => {
    const base = FOUND.citations[0];
    expect(citationPlace(base)).toBe("p. 1");
    expect(citationPlace({ ...base, page: null, sheet: "Matrix" })).toBe("sheet Matrix");
    expect(citationPlace({ ...base, page: null, section: "Plan > 7 Consultation" })).toBe("7 Consultation");
  });
});
