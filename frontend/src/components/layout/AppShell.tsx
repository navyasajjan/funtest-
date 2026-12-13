import { Link, NavLink, Outlet } from "react-router-dom";

import { projectsApi } from "../../api/projects";
import { useAsync } from "../../hooks/useAsync";
import { useTheme } from "../../hooks/useTheme";

function Mark() {
  return (
    <span className="brand-mark" aria-hidden="true">
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
        <path d="M9 12l2 2 4-4" /><circle cx="12" cy="12" r="9" />
      </svg>
    </span>
  );
}

export function AppShell() {
  const { theme, toggle } = useTheme();
  const projects = useAsync(projectsApi.list, []);
  return (
    <div className="shell">
      <aside className="sidebar">
        <Link to="/" className="brand"><Mark />FunTest</Link>
        <nav className="side-nav" aria-label="Main">
          <NavLink to="/" end className={({ isActive }) => `side-link${isActive ? " active" : ""}`}>All projects</NavLink>
          {(projects.data?.length ?? 0) > 0 && <div className="side-label">Projects</div>}
          {projects.data?.map((p) => (
            <NavLink key={p.id} to={`/projects/${p.id}`} className={({ isActive }) => `side-link${isActive ? " active" : ""}`}>{p.name}</NavLink>
          ))}
        </nav>
        <div className="side-foot">
          <button className="btn btn-ghost btn-sm" onClick={toggle} aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} theme`}>
            {theme === "dark" ? "☀  Light" : "☾  Dark"}
          </button>
        </div>
      </aside>
      <main className="main">
        <Outlet context={{ reloadProjects: projects.reload }} />
      </main>
    </div>
  );
}
