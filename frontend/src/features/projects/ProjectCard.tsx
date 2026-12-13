import { Link } from "react-router-dom";

import type { Project } from "../../api/types";
import { Pill } from "../../components/ui/Pill";

export function ProjectCard({ project }: { project: Project }) {
  const s = project.settings;
  return (
    <Link to={`/projects/${project.id}`} className="card link-card">
      <h2>{project.name}</h2>
      <p className="muted small">{project.description || "No description yet."}</p>
      <div className="row">
        <Pill tone="idle" title="What the AI may see">{s.ai_mode === "off" ? "AI off" : `AI: ${s.ai_mode}`}</Pill>
        {s.safety_mode === "read_only" && <Pill tone="idle" title="Never submits forms">Look, don't change</Pill>}
      </div>
    </Link>
  );
}
