import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { appsApi } from "../../api/apps";
import { projectsApi } from "../../api/projects";
import { runsApi } from "../../api/runs";
import type { App, Environment, Run } from "../../api/types";
import { Async, ErrorBox } from "../../components/ui/StateViews";
import { useAsync } from "../../hooks/useAsync";
import { CasesCard } from "../cases/CasesCard";
import { ChangesCard } from "../cases/ChangesCard";
import { AppMapCard } from "../discovery/AppMapCard";
import { ActionHistory } from "./ActionHistory";
import { DiscoveryExplorer } from "./DiscoveryExplorer";
import { ElementsTable } from "./ElementsTable";
import { EvidenceGallery } from "./EvidenceGallery";
import { Execution } from "./Execution";
import { JourneyExplorer } from "./JourneyExplorer";
import { MediaTesting } from "./MediaTesting";
import { OverviewSection } from "./OverviewSection";
import { runCases, runnableEnv, type Preset } from "./presets";
import { QuickRetest } from "./QuickRetest";
import { Reports } from "./Reports";
import { Suites } from "./Suites";

export const SECTIONS = [
  { key: "overview", label: "Overview" },
  { key: "explorer", label: "Screen explorer" },
  { key: "journeys", label: "Journeys" },
  { key: "map", label: "App map" },
  { key: "elements", label: "Screens and elements" },
  { key: "actions", label: "Action history" },
  { key: "cases", label: "Test cases" },
  { key: "suites", label: "Test suites" },
  { key: "runs", label: "Test runs" },
  { key: "media", label: "Video and audio" },
  { key: "evidence", label: "Screenshots and evidence" },
  { key: "reports", label: "Reports" },
  { key: "retest", label: "Quick retest" },
] as const;
export type SectionKey = (typeof SECTIONS)[number]["key"];

/** What every section gets: where it is, the app, its runs, and one way to start a run. */
export interface Ws {
  projectId: number;
  appId: number;
  app: App;
  env: Environment | undefined; // the environment runs go to (first with permission)
  runs: Run[];
  running: boolean;
  starting: boolean;
  start: (p: Preset) => void;
  path: (section: SectionKey, search?: string) => string;
  refreshKey: unknown;
}

const LIVE = ["queued", "running", "waiting_otp"];

export function WorkspacePage() {
  const params = useParams();
  const projectId = Number(params.projectId), appId = Number(params.appId);
  const section = (SECTIONS.find((s) => s.key === params.section)?.key ?? "overview") as SectionKey;
  const navigate = useNavigate();
  const project = useAsync(() => projectsApi.get(projectId), [projectId]);
  const app = useAsync(() => appsApi.get(projectId, appId), [projectId, appId]);
  const allRuns = useAsync(() => runsApi.list(projectId), [projectId]);
  const [starting, setStarting] = useState(false);
  const [startErr, setStartErr] = useState<unknown>(null);
  const [finished, setFinished] = useState(0); // bumps when a run ends, so sections reload

  const path = (s: SectionKey, search = "") => `/projects/${projectId}/apps/${appId}/${s}${search}`;

  return (
    <Async {...app} what="Loading app">
      {(a) => {
        const env = runnableEnv(a);
        const envIds = a.environments.map((e) => e.id);
        const runs = (allRuns.data ?? []).filter((r) => r.environment_id != null && envIds.includes(r.environment_id));
        async function start(p: Preset) {
          if (!env) return;
          setStarting(true);
          setStartErr(null);
          try {
            const r = await runsApi.start(projectId, p.kind, p.params, env.id);
            allRuns.reload();
            navigate(path("runs", `?run=${r.id}`));
          } catch (e) { setStartErr(e); } finally { setStarting(false); }
        }
        const ws: Ws = {
          projectId, appId, app: a, env, runs, starting, start, path, refreshKey: finished,
          running: (allRuns.data ?? []).some((r) => LIVE.includes(r.state)),
        };
        const onRunEnded = () => { allRuns.reload(); setFinished((n) => n + 1); };
        return (
          <div className="ws">
            <nav className="ws-nav" aria-label="App sections">
              <div className="crumb"><Link to="/">Projects</Link> / <Link to={`/projects/${projectId}`}>{project.data?.name ?? "Project"}</Link></div>
              <h1 className="ws-title">{a.name}</h1>
              {SECTIONS.map((s) => (
                <Link key={s.key} to={path(s.key)} className={`side-link${s.key === section ? " active" : ""}`}
                      aria-current={s.key === section ? "page" : undefined}>{s.label}</Link>
              ))}
            </nav>
            <div className="ws-body">
              {!env && <div className="notice"><span>Needs permission: record permission for this app on the project page before running tests.</span>
                <Link className="btn btn-sm" to={`/projects/${projectId}`}>Go to project</Link></div>}
              {startErr != null && <ErrorBox error={startErr} />}
              {section === "overview" && <OverviewSection ws={ws} />}
              {section === "explorer" && <DiscoveryExplorer ws={ws} />}
              {section === "journeys" && <JourneyExplorer ws={ws} />}
              {section === "map" && <AppMapCard projectId={projectId} appId={appId} refreshKey={finished} />}
              {section === "elements" && <ElementsTable ws={ws} />}
              {section === "actions" && <ActionHistory ws={ws} />}
              {section === "cases" && (
                <>
                  <ChangesCard projectId={projectId} appId={appId} refreshKey={finished} />
                  <CasesCard projectId={projectId} appId={appId} appName={a.name} startUrl={a.environments[0]?.base_url ?? ""} refreshKey={finished}
                             isWeb={a.kind === "web"} busy={starting || ws.running} canRun={!!env}
                             onTest={(ids) => start(runCases(ids))} />
                </>
              )}
              {section === "suites" && <Suites ws={ws} />}
              {section === "runs" && <Execution ws={ws} onRunEnded={onRunEnded} />}
              {section === "media" && <MediaTesting ws={ws} />}
              {section === "evidence" && <EvidenceGallery ws={ws} />}
              {section === "reports" && <Reports ws={ws} />}
              {section === "retest" && <QuickRetest ws={ws} />}
            </div>
          </div>
        );
      }}
    </Async>
  );
}
