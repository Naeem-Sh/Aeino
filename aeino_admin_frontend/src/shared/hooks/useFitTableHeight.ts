import { useCallback, useLayoutEffect, useRef, useState } from "react";

/**
 * Height handed to the table body before the first measurement lands. Replaced
 * synchronously inside `useLayoutEffect`, so it never reaches the screen — but
 * it has to be a real number, because Antd only splits the table into a fixed
 * header plus a scrolling `.ant-table-body` when `scroll.y` is set, and that
 * element is what the measurement reads.
 */
export const SEED_BODY_HEIGHT = 300;

/** Floor, so a very short viewport still shows a row or two instead of nothing. */
export const MIN_BODY_HEIGHT = 96;

export interface TableGeometry {
  /** Usable height of the element wrapping the table, padding included. */
  containerHeight: number;
  /** Viewport-relative top of that wrapper. */
  containerTop: number;
  /** Viewport-relative top of Antd's `.ant-table-body`. */
  bodyTop: number;
  /** Viewport-relative bottom of `.ant-table-body`. */
  bodyBottom: number;
  /** Viewport-relative bottom of Antd's `.ant-table-wrapper`. */
  wrapperBottom: number;
}

/**
 * How tall the table body may be for the whole table to fit its container.
 *
 * Split out as a pure function because the interesting part is the arithmetic,
 * and jsdom reports every rect as zero — this is the only piece a test can
 * actually pin down.
 *
 * `bodyTop - containerTop` is everything stacked above the body (the top pager,
 * the pinned header); `wrapperBottom - bodyBottom` is everything below it (a
 * bottom pager, a summary row, a footer). Neither term moves when the body's own
 * height changes, so feeding the result back in reproduces it — one pass, no
 * oscillation.
 */
export function computeTableBodyHeight(g: TableGeometry): number {
  const above = g.bodyTop - g.containerTop;
  const below = g.wrapperBottom - g.bodyBottom;
  return Math.max(MIN_BODY_HEIGHT, Math.round(g.containerHeight - above - below));
}

/**
 * Measures how much vertical room is left for an Antd table's body, so the rows
 * scroll inside the card instead of stretching the page.
 *
 * The alternative — `scroll={{ y: "calc(100vh - 420px)" }}` — needs a different
 * hand-tuned offset on every page, because the filter bar above the table is a
 * different height on each one, and every one of those offsets is wrong the
 * moment a filter wraps onto a second line. This reads the real geometry instead.
 *
 * Put `containerRef` on a `height: 100%; overflow: hidden` element that wraps
 * *only* the table, and pass `scrollY` as the table's `scroll.y`. `FitTableCard`
 * already does both.
 */
export function useFitTableHeight() {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [scrollY, setScrollY] = useState(SEED_BODY_HEIGHT);

  const measure = useCallback(() => {
    const el = containerRef.current;
    if (!el) return;
    const wrapper = el.querySelector<HTMLElement>(".ant-table-wrapper");
    const body = el.querySelector<HTMLElement>(".ant-table-body");
    // Absent on the very first paint of a lazily-mounted table (a tab that has
    // never been opened). Keeping the previous value beats resetting to the seed.
    if (!wrapper || !body) return;

    const bodyRect = body.getBoundingClientRect();
    const next = computeTableBodyHeight({
      containerHeight: el.clientHeight,
      containerTop: el.getBoundingClientRect().top,
      bodyTop: bodyRect.top,
      bodyBottom: bodyRect.bottom,
      wrapperBottom: wrapper.getBoundingClientRect().bottom,
    });
    setScrollY((prev) => (Math.abs(prev - next) < 1 ? prev : next));
  }, []);

  // Deliberately every render, not a dependency list: the overhead above the
  // body changes when the pager appears after the first page of data loads, and
  // that is a plain re-render with no observable size change on the container.
  useLayoutEffect(measure);

  useLayoutEffect(() => {
    const el = containerRef.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    // The container's own height only ever changes with the viewport — it never
    // follows the body height, so observing it cannot feed back into itself.
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    return () => observer.disconnect();
  }, [measure]);

  return { containerRef, scrollY };
}
