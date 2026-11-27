import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { DocumentViewer, documentKind } from "./DocumentViewer";

const apiBlob = vi.fn();
vi.mock("../api", async (original) => ({ ...(await original<typeof import("../api")>()), apiBlob: (...a: unknown[]) => apiBlob(...a) }));
vi.mock("./PdfPage", () => ({ loadPdf: vi.fn(), PdfPage: () => null }));

beforeEach(() => {
  URL.createObjectURL = vi.fn(() => "blob:test");
  URL.revokeObjectURL = vi.fn();
});
afterEach(() => {
  cleanup();
  apiBlob.mockReset();
});

describe("documentKind", () => {
  it("shows PDFs and photos, and offers everything else as a download", () => {
    expect(documentKind("COC Public Liability 26-27.pdf")).toBe("pdf");
    expect(documentKind("IMG_20260120_091547.JPG")).toBe("image");
    expect(documentKind("IVH SMP Rev B FINAL.docx")).toBe("other");
    expect(documentKind("Chem register + SDS list.xlsx")).toBe("other");
  });
});

describe("DocumentViewer", () => {
  const base = { page: null, sheet: null, section: null, quotes: ["Insured | Isaac Valley Hydraulics Pty Ltd"] };

  it("fetches the document by its encoded name and shows a photo", async () => {
    apiBlob.mockResolvedValue(new Blob(["jpg"], { type: "image/jpeg" }));
    render(<DocumentViewer target={{ ...base, file: "IMG_20260120_091547.jpg", page: 1 }} onClose={() => {}} />);
    expect((await screen.findByRole("img")).getAttribute("src")).toBe("blob:test");
    expect(apiBlob).toHaveBeenCalledWith("/documents/IMG_20260120_091547.jpg");
    expect(screen.getByText("“Insured | Isaac Valley Hydraulics Pty Ltd”")).toBeTruthy();
  });

  it("offers a Word file as a download, naming the cited section", async () => {
    apiBlob.mockResolvedValue(new Blob(["docx"]));
    render(<DocumentViewer target={{ ...base, file: "Chem register + SDS list.xlsx", sheet: "Register" }} onClose={() => {}} />);
    expect(await screen.findByText(/the Register sheet/)).toBeTruthy();
    const link = screen.getByRole("link", { name: "Download" });
    expect(link.getAttribute("download")).toBe("Chem register + SDS list.xlsx");
    expect(apiBlob).toHaveBeenCalledWith("/documents/Chem%20register%20%2B%20SDS%20list.xlsx");
  });

  it("says so when the document can't be fetched", async () => {
    apiBlob.mockRejectedValue(new Error("Not Found"));
    render(<DocumentViewer target={{ ...base, file: "gone.pdf" }} onClose={() => {}} />);
    expect(await screen.findByText(/Couldn't open the document: Not Found/)).toBeTruthy();
  });

  it("closes with the button, Escape, or a click outside", async () => {
    apiBlob.mockResolvedValue(new Blob(["x"]));
    const onClose = vi.fn();
    render(<DocumentViewer target={{ ...base, file: "a.docx" }} onClose={onClose} />);
    fireEvent.click(screen.getByRole("button", { name: "Close the document" }));
    fireEvent.keyDown(window, { key: "Escape" });
    fireEvent.click(screen.getByRole("dialog").parentElement!);
    expect(onClose).toHaveBeenCalledTimes(3);
  });
});
