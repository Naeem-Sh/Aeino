/**
 * Last line of defence against a blank page.
 *
 * React unmounts the whole tree when a render throws and nothing catches it,
 * which leaves `#root` empty — a white screen with no message, no way back, and
 * nothing in the UI to report. That is the worst possible failure on a guest
 * surface: someone mid-gift sees the site "break" with no explanation.
 *
 * This boundary keeps the failure local to a card the visitor can act on:
 * retry (re-render the same route) or reload. The error itself is re-thrown to
 * the console by React, so debugging is unchanged.
 *
 * Deliberately not translated through i18next: a failure early enough to hit
 * this boundary may be the i18n bundle itself, and a fallback that throws is no
 * fallback at all. The strings are Persian per the UI language policy.
 */

import { Component, type ErrorInfo, type ReactNode } from "react";

interface Props {
  children: ReactNode;
}

interface State {
  error: Error | null;
}

export default class AppErrorBoundary extends Component<Props, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    // Kept as a console error on purpose — there is no client error-reporting
    // sink yet, and swallowing it here would make the boundary hide bugs
    // instead of only hiding the blank page.
    console.error("Unhandled render error", error, info.componentStack);
  }

  render(): ReactNode {
    const { error } = this.state;
    if (!error) return this.props.children;

    return (
      <div
        dir="rtl"
        className="min-h-dvh flex items-center justify-center bg-gray-50 px-6 text-center"
      >
        <div className="w-full max-w-sm bg-white rounded-3xl border border-gray-100 shadow-sm p-8">
          <h1 className="text-base font-bold text-gray-900 mb-2">مشکلی پیش آمد</h1>
          <p className="text-sm text-gray-500 leading-relaxed mb-6">
            این صفحه به‌درستی بارگذاری نشد. یک‌بار دیگر تلاش کنید؛ اگر باز هم تکرار شد، صفحه را
            تازه‌سازی کنید.
          </p>
          <div className="flex items-center justify-center gap-3">
            <button
              type="button"
              onClick={() => this.setState({ error: null })}
              className="px-4 py-2 rounded-xl bg-primary text-white text-sm font-bold"
            >
              تلاش دوباره
            </button>
            <button
              type="button"
              onClick={() => window.location.reload()}
              className="px-4 py-2 rounded-xl border border-gray-200 text-sm font-bold text-gray-700"
            >
              تازه‌سازی صفحه
            </button>
          </div>
        </div>
      </div>
    );
  }
}
