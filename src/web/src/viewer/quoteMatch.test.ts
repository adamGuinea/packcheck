import { describe, expect, it } from "vitest";
import { findQuoteItems, flatten } from "./quoteMatch";

describe("flatten", () => {
  it("ignores case, whitespace, dash style, curly quotes and table bars", () => {
    expect(flatten("Period of insurance | From 4:00 pm – 18/01/2027 “x”")).toBe(flatten('period of insurance from 4:00pm - 18/01/2027 "x"'));
  });
});

describe("findQuoteItems", () => {
  const items = ["Certificate of Currency", "Period of insurance", "From 4:00 pm 18/01/2026", "to 4:00 pm 18/01/2027", "Limit"];

  it("finds the items a quote runs across", () => {
    expect([...findQuoteItems(items, "4:00 pm 18/01/2026 to 4:00 pm 18/01/2027")]).toEqual([2, 3]);
  });

  it("matches a table-row quote from Document Intelligence against the PDF's own text", () => {
    expect([...findQuoteItems(items, "Period of insurance | From 4:00 pm 18/01/2026 to 4:00 pm 18/01/2027")]).toEqual([1, 2, 3]);
  });

  it("falls back to the longest cell that is on the page", () => {
    expect([...findQuoteItems(items, "Policy number | NOT ON THIS PAGE | Period of insurance")]).toEqual([1]);
  });

  it("finds nothing when the words aren't there, or the cell is too short to trust", () => {
    expect(findQuoteItems(items, "an asbestos management plan").size).toBe(0);
    expect(findQuoteItems(items, "nothing here | Limit").size).toBe(0);
  });
});
