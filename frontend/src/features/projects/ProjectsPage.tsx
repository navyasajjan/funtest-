import { useState } from "react";
import { useNavigate, useOutletContext } from "react-router-dom";

import { projectsApi } from "../../api/projects";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { Async, Empty } from "../../components/ui/StateViews";
import { useAsync } from "../../hooks/useAsync";
import { ProjectCard } from "./ProjectCard";
import { ProjectForm } from "./ProjectForm";

export function ProjectsPage() {
  const projects = useAsync(projectsApi.list, []);
  const [adding, setAdding] = useState(false);
  const navigate = useNavigate();
  const { reloadProjects } = useOutletContext<{ reloadProjects: () => void }>();

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>Your projects</h1>
          <p>Give us a website and we explore it, write the tests, run them and tell you what's broken.</p>
        </div>
        {!adding && (projects.data?.length ?? 0) > 0 && <Button variant="primary" onClick={() => setAdding(true)}>New project</Button>}
      </div>

      {adding && (
        <Card title="New project" subtitle="A project groups the websites of one product, with their tests and results.">
          <ProjectForm onCancel={() => setAdding(false)} onCreated={(p) => { reloadProjects(); navigate(`/projects/${p.id}`); }} />
        </Card>
      )}

      <Async {...projects} what="Loading projects" isEmpty={(d) => d.length === 0 && !adding}
             empty={<Card><Empty title="Start your first project">It takes a name; you add the website next.
               <div style={{ marginTop: ".9rem" }}><Button variant="primary" onClick={() => setAdding(true)}>New project</Button></div></Empty></Card>}>
        {(list) => <div className="grid">{list.map((p) => <ProjectCard key={p.id} project={p} />)}</div>}
      </Async>
    </div>
  );
}
