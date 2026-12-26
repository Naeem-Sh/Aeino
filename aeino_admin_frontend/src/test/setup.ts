import '@testing-library/jest-dom'

// jsdom doesn't implement matchMedia — antd's responsive-observer hooks
// (Grid breakpoints, Steps, etc.) call it on mount and crash without this.
if (typeof window !== 'undefined' && !window.matchMedia) {
  window.matchMedia = (query: string) =>
    ({
      matches: false,
      media: query,
      onchange: null,
      addListener: () => {},
      removeListener: () => {},
      addEventListener: () => {},
      removeEventListener: () => {},
      dispatchEvent: () => false,
    }) as unknown as MediaQueryList
}
