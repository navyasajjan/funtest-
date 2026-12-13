import type { ReactNode } from "react";

/** The three states every async view needs (loading, empty, error), so none gets forgotten. */

export function Loading({ what = "Loading" }: { what?: string }) {
  return (
    <div className="skeleton" role="status" aria-label={what}>
      <i /><i /><i />
    </div>
  );
}

export function Empty({ title, children }: { title?: string; children?: ReactNode }) {
  return (
    <div className="empty">
      {title && <div className="empty-title">{title}</div>}
      {children && <div>{children}</div>}
    </div>
  );
}

export function ErrorBox({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const msg = error instanceof Error ? error.message : String(error);
  return (
    <div className="alert" role="alert">
      <span>Something went wrong. {msg}</span>
      {onRetry && <button className="btn btn-sm" onClick={onRetry}>Try again</button>}
    </div>
  );
}

interface AsyncProps<T> {
  data: T | undefined;
  error: unknown;
  loading: boolean;
  reload?: () => void;
  isEmpty?: (d: T) => boolean;
  empty?: ReactNode;
  what?: string;
  children: (d: T) => ReactNode;
}

/** Renders the right state for one async value: error first, then loading, then empty, then the content. */
export function Async<T>({ data, error, loading, reload, isEmpty, empty, what, children }: AsyncProps<T>) {
  if (error) return <ErrorBox error={error} onRetry={reload} />;
  if (data === undefined) return loading ? <Loading what={what} /> : null;
  if (isEmpty?.(data)) return <>{empty}</>;
  return <>{children(data)}</>;
}
