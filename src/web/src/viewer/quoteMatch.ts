// Finding a cited quote among a PDF page's text items, so the viewer can highlight it (#22).
//
// The quote comes from Document Intelligence's text of the page (via /ask), and the items from the PDF's own text
// layer, so they differ in spacing, case, dash style and table markup. Both are flattened the same way first.

const DASHES = /[‐-―−]/g;
const QUOTES = /[‘’]/g;
const DOUBLE_QUOTES = /[“”]/g;

/** Lower case, no whitespace, every dash a hyphen, straight quotes, and no "|" (table cell separators in the quote). */
export function flatten(s: string): string {
  return s
    .toLowerCase()
    .replace(DASHES, "-")
    .replace(QUOTES, "'")
    .replace(DOUBLE_QUOTES, '"')
    .replace(/[\s|]+/g, "");
}

/**
 * The indexes of the text items the quote spans, or an empty set if it isn't on the page. When the whole quote
 * isn't found, its longest run that is (at least 12 characters, split at table cells) is used instead, so a quote
 * stitched from several cells still lights up its main part.
 */
export function findQuoteItems(items: string[], quote: string): Set<number> {
  const starts: number[] = [];
  let text = "";
  for (const item of items) {
    starts.push(text.length);
    text += flatten(item);
  }

  const candidates = [quote, ...quote.split("|").sort((a, b) => flatten(b).length - flatten(a).length)];
  for (const candidate of candidates) {
    const q = flatten(candidate);
    if (q.length < (candidate === quote ? 1 : 12)) continue;
    const at = text.indexOf(q);
    if (at < 0) continue;
    const end = at + q.length;
    const hit = new Set<number>();
    items.forEach((_, i) => {
      const from = starts[i];
      const to = i + 1 < starts.length ? starts[i + 1] : text.length;
      if (to > at && from < end && to > from) hit.add(i);
    });
    return hit;
  }
  return new Set();
}
