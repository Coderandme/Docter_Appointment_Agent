import { Component } from "react";

/**
 * Safety net: if any part of the dashboard throws while rendering, show a
 * message with a reload button instead of a blank white page.
 */
export default class ErrorBoundary extends Component {
  state = { error: null };

  static getDerivedStateFromError(error) {
    return { error };
  }

  componentDidCatch(error, info) {
    console.error("Dashboard crashed:", error, info.componentStack);
  }

  render() {
    if (!this.state.error) return this.props.children;
    return (
      <div className="crash">
        <h2>Something went wrong on this page.</h2>
        <p>{String(this.state.error.message || this.state.error)}</p>
        <button onClick={() => window.location.reload()}>Reload</button>
      </div>
    );
  }
}
