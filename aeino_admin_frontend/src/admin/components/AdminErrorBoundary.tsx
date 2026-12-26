/**
 * Keeps a failing page from taking the whole panel down.
 *
 * Every admin page is `lazy()`-loaded behind a Suspense fallback, and Suspense
 * only handles the pending state — a chunk that fails to load (a stale
 * index.html pointing at hashed files a deploy has already replaced, a dropped
 * connection mid-navigation) throws, and with no boundary above it React
 * unmounts the entire tree. The operator sees a blank white panel with no menu
 * and no way back: the symptom is "I clicked a menu item and everything
 * disappeared", and the only recovery is knowing to reload.
 *
 * A render error inside a page has exactly the same effect, so the boundary
 * sits between the shell and the routed page: the sidebar, the environment
 * banner and the admin's identity all stay on screen, and the failure is
 * reported where it happened with a retry that re-mounts just that page.
 */

import { Component, type ErrorInfo, type ReactNode } from "react";
import { Button, Result, Typography } from "antd";

const { Paragraph, Text } = Typography;

interface Props {
  /** Changing this resets the boundary — pass the route path so navigating
   *  away from a broken page clears the error instead of pinning it. */
  resetKey?: string;
  children: ReactNode;
}

interface State {
  error: Error | null;
}

export class AdminErrorBoundary extends Component<Props, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  componentDidUpdate(prev: Props): void {
    if (prev.resetKey !== this.props.resetKey && this.state.error) {
      this.setState({ error: null });
    }
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    console.error("Admin page crashed", error, info.componentStack);
  }

  render(): ReactNode {
    const { error } = this.state;
    if (!error) return this.props.children;

    return (
      <Result
        status="error"
        title="این صفحه باز نشد"
        subTitle="خطایی هنگام نمایش این صفحه رخ داد. بقیه‌ی پنل سالم است و می‌توانید از منو به صفحه‌ی دیگری بروید."
        extra={[
          <Button key="retry" type="primary" onClick={() => this.setState({ error: null })}>
            تلاش دوباره
          </Button>,
          <Button key="reload" onClick={() => window.location.reload()}>
            تازه‌سازی صفحه
          </Button>,
        ]}
      >
        <Paragraph type="secondary" style={{ marginBottom: 0 }}>
          <Text code copyable={{ text: error.message }}>
            {error.message}
          </Text>
        </Paragraph>
      </Result>
    );
  }
}
