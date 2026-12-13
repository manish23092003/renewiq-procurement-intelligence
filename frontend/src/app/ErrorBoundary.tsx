import React from 'react';
import { AlertTriangle, RotateCcw } from 'lucide-react';

interface ErrorBoundaryState {
  hasError: boolean;
  message: string;
}

export class AppErrorBoundary extends React.Component<
  { children: React.ReactNode },
  ErrorBoundaryState
> {
  constructor(props: { children: React.ReactNode }) {
    super(props);
    this.state = { hasError: false, message: '' };
  }

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return {
      hasError: true,
      message: error.message || 'An unexpected rendering error occurred.',
    };
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="flex min-h-screen items-center justify-center bg-canvas p-6">
          <div className="max-w-md rounded-md border border-red-200 bg-surface p-6 shadow-sm">
            <div className="flex items-center gap-2.5 text-danger">
              <AlertTriangle className="h-5 w-5" aria-hidden="true" />
              <h1 className="text-base font-semibold">Application Render Error</h1>
            </div>
            <p className="mt-2 text-sm text-muted">{this.state.message}</p>
            <div className="mt-4 flex items-center gap-2">
              <button
                type="button"
                onClick={() => {
                  this.setState({ hasError: false, message: '' });
                  window.location.assign('/overview');
                }}
                className="inline-flex min-h-9 items-center gap-1.5 rounded bg-primary px-3.5 py-2 text-xs font-medium text-white hover:bg-primary-hover"
              >
                <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                Return to Command Center
              </button>
            </div>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}
