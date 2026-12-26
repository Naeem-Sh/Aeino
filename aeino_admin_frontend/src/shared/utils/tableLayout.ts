/**
 * Body height for a table that is *not* the page's main table — one inside a
 * drawer, a modal, an expanded row, or stacked with siblings under one heading.
 *
 * Those tables cannot be measured against the viewport the way `useFitTableHeight`
 * measures the main one, because the space they sit in is the container's, not the
 * page's. A fixed cap still buys the thing that matters: the rows scroll under a
 * pinned header instead of stretching the drawer or the modal until its buttons
 * are off screen.
 *
 * Sized to show roughly eight `size="small"` rows — enough that a short list needs
 * no scrolling at all, and the scrollbar only appears once the list is long enough
 * for the container to have grown past comfortable.
 */
export const NESTED_TABLE_BODY_HEIGHT = 320;

/**
 * The same idea for a table that shares a page with several others (a report made
 * of two or three stacked tables). Taller than the nested cap, because the page —
 * not a drawer — is what is being kept to a readable length.
 */
export const STACKED_TABLE_BODY_HEIGHT = 420;
