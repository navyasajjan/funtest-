import { createBrowserRouter, RouterProvider } from "react-router-dom";

import { AppShell } from "./components/layout/AppShell";
import { Empty } from "./components/ui/StateViews";
import { ProjectPage } from "./features/projects/ProjectPage";
import { ProjectsPage } from "./features/projects/ProjectsPage";
import { WorkspacePage } from "./features/workspace/WorkspacePage";

const router = createBrowserRouter([
  {
    element: <AppShell />,
    children: [
      { path: "/", element: <ProjectsPage /> },
      { path: "/projects/:projectId", element: <ProjectPage /> },
      { path: "/projects/:projectId/apps/:appId/:section?", element: <WorkspacePage /> },
      { path: "*", element: <Empty>Page not found.</Empty> },
    ],
  },
]);

export function App() {
  return <RouterProvider router={router} />;
}
