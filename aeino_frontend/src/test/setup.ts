import '@testing-library/jest-dom'

// jsdom implements neither of these, and Radix's popper layer calls both the
// moment a floating surface (popover, tooltip, dropdown) mounts. Without the
// stubs any test that opens one dies inside Radix rather than in the component
// under test. Minimal no-ops: the tests assert behaviour and text, never
// measured geometry.
if (!('ResizeObserver' in globalThis)) {
  globalThis.ResizeObserver = class {
    observe(): void {}
    unobserve(): void {}
    disconnect(): void {}
  } as unknown as typeof ResizeObserver
}

if (!('DOMRect' in globalThis)) {
  globalThis.DOMRect = class {
    constructor(
      public x = 0,
      public y = 0,
      public width = 0,
      public height = 0,
    ) {}
    get top() {
      return this.y
    }
    get left() {
      return this.x
    }
    get right() {
      return this.x + this.width
    }
    get bottom() {
      return this.y + this.height
    }
    static fromRect(rect?: DOMRectInit) {
      return new DOMRect(rect?.x, rect?.y, rect?.width, rect?.height)
    }
    toJSON() {
      return { ...this }
    }
  } as unknown as typeof DOMRect
}
