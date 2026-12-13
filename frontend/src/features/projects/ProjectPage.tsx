import { useState } from "react";
import { Link, useParams } from "react-router-dom";

import { appsApi } from "../../api/apps";
import { projectsApi } from "../../api/projects";
import { runsApi } from "../../api/runs";
import type { App } from "../../api/types";
import { Card } from "../../components/ui/Card";
import { Async, Empty, ErrorBox } from "../../components/ui/StateViews";
import { Tabs } from "../../components/ui/Tabs";
import { useAsync } from "../../hooks/useAsync";
import { AppsCard } from "../apps/AppsCard";
import type { RunChoice } from "../apps/EnvironmentRow";
import { CasesCard } from "../cases/CasesCard";
import { ChangesCard } from "../cases/ChangesCard";
import { AppMapCard } from "../discovery/AppMapCard";
import { ResultsPanel } from "../results/ResultsPanel";
import { RunLive } from "../runs/RunLive";
import { RunsTable } from "../runs/RunsTable";
import { SettingsCard } from "./SettingsCard";

type TabKey = "overview" | "tests" | "map" | "history" | "settings";

export function ProjectPage() {
  const projectId = Number(useParams().projectId);
  const project = useAsync(() => projectsApi.get(projectId), [projectId]);
  const runs = useAsync(() => runsApi.list(projectId), [projectId]);
  const apps = useAsync(() => appsApi.list(projectId), [projectId]);
  const [tab, setTab] = useState<TabKey>("overview");
  const [selectedRun, setSelectedRun] = useState<number | null>(null);
  const [appId, setAppId] = useState<number | null>(null);
  const [starting, setStarting] = useState(false);
  const [startErr, setStartErr] = useState<unknown>(null);
  const [finished, setFinished] = useState(0); // bumps when a run ends: results and tests reload

  const run = runs.data?.find((r) => r.id === (selectedRun ?? runs.data?.[0]?.id));
  // runs on one site queue behind each other; the buttons stay off until the current one ends, so nothing is started twice
  const running = runs.data?.some((r) => r.state === "queued" || r.state === "running" || r.state === "waiting_otp") ?? false;
  const app: App | undefined = apps.data?.find((a) => a.id === appId) ?? apps.data?.[0];

  async function start(choice: RunChoice, envId: number, forApp: number) {
    setStarting(true);
    setStartErr(null);
    try {
      const params = choice.caseIds ? { case_ids: choice.caseIds } : choice.levels ? { levels: choice.levels } : choice.suite ? { suite: choice.suite } : {};
      const r = await runsApi.start(projectId, choice.kind, params, envId);
      setSelectedRun(r.id);
      setAppId(forApp);
      setTab("overview");
      runs.reload();
    } catch (e) {
      setStartErr(e);
    } finally {
      setStarting(false);
    }
  }

  return (
    <Async {...project} what="Loading project">
      {(p) => (
        <div className="page">
          <div className="page-head">
            <div>
              <div className="crumb"><Link to="/">Projects</Link></div>
              <h1>{p.name}</h1>
              {p.description && <p>{p.description}</p>}
            </div>
          </div>

          <Tabs<TabKey> label="Project sections" value={tab} onChange={setTab} tabs={[
            { key: "overview", label: "Overview" },
            { key: "tests", label: "Tests" },
            { key: "map", label: "Map" },
            { key: "history", label: "History", count: runs.data?.length },
            { key: "settings", label: "Settings" },
          ]} />

          {startErr != null && <ErrorBox error={startErr} />}

          {tab === "overview" && (
            <>
              <AppsCard projectId={projectId} starting={starting || running} selectedApp={app?.id ?? null}
                        onSelectApp={(a) => { setAppId(a.id); apps.reload(); }} onStart={start} />
              {run && <RunLive key={run.id} projectId={projectId} runId={run.id} kind={run.kind}
                               onChanged={() => { runs.reload(); setFinished((n) => n + 1); }} />}
              {run && !["discover", "ping", "login"].includes(run.kind) && run.state !== "queued" && (
                <ResultsPanel projectId={projectId} runId={run.id} refreshKey={`${finished}-${run.state}`} />
              )}
            </>
          )}

          {tab === "tests" && (app ? (
            <>
              {(apps.data?.length ?? 0) > 1 && (
                <div className="chips" role="group" aria-label="Website">
                  {apps.data!.map((a) => <button key={a.id} className="chip" aria-pressed={a.id === app.id} onClick={() => setAppId(a.id)}>{a.name}</button>)}
                </div>
              )}
              <ChangesCard projectId={projectId} appId={app.id} refreshKey={finished} />
              <CasesCard projectId={projectId} appId={app.id} appName={app.name} startUrl={app.environments[0]?.base_url ?? ""} refreshKey={finished} isWeb={app.kind === "web"}
                         busy={starting || running} canRun={!!app.environments[0]?.approved}
                         onTest={(ids) => start({ kind: "execute", caseIds: ids }, app.environments[0].id, app.id)} />
            </>
          ) : <Card><Empty title="No tests yet">Add a website on the Overview tab; its tests are written for you when it is explored.</Empty></Card>)}

          {tab === "map" && (app ? (
            <>
              {(apps.data?.length ?? 0) > 1 && (
                <div className="chips" role="group" aria-label="App">
                  {apps.data!.map((a) => <button key={a.id} className="chip" aria-pressed={a.id === app.id} onClick={() => setAppId(a.id)}>{a.name}</button>)}
                </div>
              )}
              <AppMapCard projectId={projectId} appId={app.id} refreshKey={finished} />
            </>
          ) : <Card><Empty title="No map yet">Add a website or an Android app on the Overview tab, then explore it.</Empty></Card>)}

          {tab === "settings" && <SettingsCard project={p} onSaved={(np) => project.setData(np)} />}

          {tab === "history" && (
            <Card title="History" subtitle="Every run of this project, newest first.">
              <Async {...runs} what="Loading runs" isEmpty={(d) => d.length === 0}
                     empty={<Empty title="Nothing has run yet">Start with <b>Explore and test</b> on the Overview tab.</Empty>}>
                {(list) => <RunsTable runs={list} selected={run?.id ?? null} onSelect={(id) => { setSelectedRun(id); setTab("overview"); }} />}
              </Async>
            </Card>
          )}
        </div>
      )}
    </Async>
  );
}
