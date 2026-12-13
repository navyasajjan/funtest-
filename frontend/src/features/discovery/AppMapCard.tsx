import { useState } from "react";

import { discoveryApi } from "../../api/discovery";
import type { AppMap, LearnedStep, MapScreen } from "../../api/types";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { Pill } from "../../components/ui/Pill";
import { Async, Empty, ErrorBox } from "../../components/ui/StateViews";
import { useAsync } from "../../hooks/useAsync";

const SOURCE: Record<LearnedStep["source"], string> = { rule: "found by a rule", ai: "worked out by AI", person: "shown by you" };

/** What exploring found: how to get in, then every screen grouped by feature, with where its buttons lead. */
export function AppMapCard({ projectId, appId, refreshKey }: { projectId: number; appId: number; refreshKey: unknown }) {
  const map = useAsync(() => discoveryApi.map(projectId, appId), [projectId, appId, refreshKey]);
  return (
    <Async {...map} what="Loading the app map">
      {(m) => (
        <>
          <GettingIn projectId={projectId} appId={appId} steps={m.steps} onChanged={map.reload} />
          <Screens projectId={projectId} appId={appId} map={m} />
        </>
      )}
    </Async>
  );
}

function GettingIn({ projectId, appId, steps, onChanged }: { projectId: number; appId: number; steps: LearnedStep[]; onChanged: () => void }) {
  const [busy, setBusy] = useState<number | null>(null);
  const [err, setErr] = useState<unknown>(null);

  async function forget(id: number) {
    setBusy(id);
    setErr(null);
    try { await discoveryApi.forgetStep(projectId, appId, id); onChanged(); } catch (e) { setErr(e); } finally { setBusy(null); }
  }

  return (
    <Card title="Getting in" subtitle="What stands before the app (pop-ups, a language choice, a login tab), and how it is passed. Learned once, then reused on every run.">
      {steps.length === 0 ? (
        <Empty title="Nothing to get past yet">When exploring meets a pop-up or a choice screen, the way past it shows up here.</Empty>
      ) : (
        <ul className="steps-list">
          {steps.map((s) => (
            <li key={s.id} className="row">
              <span className="muted small">{s.purpose === "login" ? "Login" : "Start"}</span>
              <span style={{ flex: 1, minWidth: 200 }}>
                {s.action === "arrived"
                  ? <>“{s.screen_title || "This screen"}” is the app itself</>
                  : <>On “{s.screen_title || "a screen"}”, press <b>{s.element_name}</b></>}
              </span>
              <Pill tone={s.source === "person" ? "pass" : s.source === "ai" ? "warn" : "idle"}>{SOURCE[s.source]}</Pill>
              <span className="small muted">used {s.uses}×</span>
              <Button variant="ghost" className="btn-sm" busy={busy === s.id} onClick={() => forget(s.id)}>Forget</Button>
            </li>
          ))}
        </ul>
      )}
      {err != null && <ErrorBox error={err} />}
    </Card>
  );
}

function Screens({ projectId, appId, map }: { projectId: number; appId: number; map: AppMap }) {
  if (!map.screens.length) {
    return <Card title="App map"><Empty title="Not explored yet">Press <b>Explore and test</b> on the Overview tab: every screen it finds shows up here, grouped by feature.</Empty></Card>;
  }
  const byFp = new Map(map.screens.map((s) => [s.fingerprint, s]));
  const groups = new Map<string, MapScreen[]>();
  for (const s of map.screens) groups.set(s.feature, [...(groups.get(s.feature) ?? []), s]);
  const unlinked = new Set(map.unlinked);

  return (
    <Card title="App map" subtitle={`${map.screens.length} screens in ${groups.size} features, from exploration v${map.version}. Arrows show what a button or link opens.`}>
      <div className="stack">
        {[...groups.entries()].map(([feature, screens]) => (
          <section key={feature} aria-label={feature}>
            <h3 className="map-feature">{feature} <span className="muted small">· {screens.length}</span></h3>
            <div className="grid">
              {screens.map((s) => {
                const opens = map.links.filter((l) => l.from_fp === s.fingerprint && byFp.has(l.to_fp));
                return (
                  <article key={s.id} className="map-screen">
                    {s.has_screenshot && <img loading="lazy" src={discoveryApi.screenshotUrl(projectId, appId, s.id)} alt={`Screen: ${s.title || s.template}`} />}
                    <div className="map-screen-body">
                      <b>{s.title || "Untitled screen"}</b>
                      <span className="small muted">{s.template.startsWith("app:") ? `${s.elements} things to tap` : s.template}</span>
                      {opens.length > 0 && (
                        <span className="small">
                          {opens.slice(0, 4).map((l) => `${l.element} → ${byFp.get(l.to_fp)!.title || byFp.get(l.to_fp)!.template}`).join(" · ")}
                          {opens.length > 4 && ` · and ${opens.length - 4} more`}
                        </span>
                      )}
                      {unlinked.has(s.fingerprint) && <span className="small muted">Reached directly, not from another screen</span>}
                    </div>
                  </article>
                );
              })}
            </div>
          </section>
        ))}
      </div>
    </Card>
  );
}
