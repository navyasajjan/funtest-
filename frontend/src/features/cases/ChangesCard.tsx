import { appsApi } from "../../api/apps";
import { ApiError } from "../../api/http";
import { Card } from "../../components/ui/Card";
import { Pill } from "../../components/ui/Pill";
import { Empty, ErrorBox, Loading } from "../../components/ui/StateViews";
import { useAsync } from "../../hooks/useAsync";

/** What the last exploration found, and what changed on the site since the one before. */
export function ChangesCard({ projectId, appId, refreshKey }: { projectId: number; appId: number; refreshKey: unknown }) {
  const m = useAsync(() => appsApi.model(projectId, appId), [projectId, appId, refreshKey]);

  let body;
  if (m.error instanceof ApiError && m.error.status === 404) body = <Empty title="Not explored yet">Choose <b>Explore and test</b> on the Overview tab.</Empty>;
  else if (m.error) body = <ErrorBox error={m.error} onRetry={m.reload} />;
  else if (!m.data) body = <Loading what="Loading what was found" />;
  else {
    const { diff, stats, features, screens } = m.data;
    const c = diff.cases;
    const changed = diff.screens_added.length || diff.screens_gone.length || (c && (c.new || c.changed || c.obsolete));
    body = (
      <div className="stack">
        <p className="muted">
          Looked at {stats.visited} pages and found {stats.screen_types} kinds of page
          {stats.skipped_same_type > 0 && <> (skipped {stats.skipped_same_type} more that looked the same)</>}.
        </p>
        <div className="row">{features.map((f) => <Pill key={f} tone="idle">{f.replace("_", " ")}</Pill>)}</div>
        {diff.from_version == null ? null : changed ? (
          <ul className="small">
            {diff.screens_added.length > 0 && <li>New pages: {diff.screens_added.map((s) => <code key={s}>{s}</code>).reduce((a, b) => <>{a}, {b}</>)}</li>}
            {diff.screens_gone.length > 0 && <li>Pages gone: {diff.screens_gone.map((s) => <code key={s}>{s}</code>).reduce((a, b) => <>{a}, {b}</>)}</li>}
            {c && <li>{c.new} new tests, {c.changed} updated, {c.obsolete} retired{c.missing_once > 0 && <>, {c.missing_once} missing this time (retired if still gone next time)</>}.</li>}
          </ul>
        ) : <p className="small muted">Nothing changed since the last time.</p>}
        <details className="disclosure">
          <summary>Kinds of page found ({screens.length})</summary>
          <ul className="small">{screens.map((s) => (
            <li key={s.id}><code>{s.template}</code> {s.title}
              {s.facts.status >= 400 && <> <Pill tone="fail">answers {s.facts.status}</Pill></>}
              {s.samples > 1 && <span className="muted"> · {s.samples} like this</span>}</li>
          ))}</ul>
        </details>
      </div>
    );
  }
  return <Card title="What exploring found" subtitle={m.data ? `Version ${m.data.version} of the site map` : undefined}>{body}</Card>;
}
