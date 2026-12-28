import { useQuery } from "@tanstack/react-query";
import { useEffect } from "react";
import { Link, Navigate, NavLink, Outlet, Route, Routes, useLocation } from "react-router-dom";
import { api } from "./api";
import { useMe, useSession, useSetMe } from "./auth";
import { AIModels } from "./pages/AIModels";
import { ApplicationPage, Applications } from "./pages/Applications";
import { AuditLog } from "./pages/AuditLog";
import { Lists } from "./pages/Lists";
import { MyActions } from "./pages/MyActions";
import { People } from "./pages/People";
import { ProposalForm } from "./pages/ProposalForm";
import { ProposalList } from "./pages/ProposalList";
import { ProposalPage } from "./pages/ProposalPage";
import { ForgotPassword, SetPassword, SignIn } from "./pages/SignIn";
import type { ActionItem } from "./types";
import { Empty, ErrorNote, Loading } from "./ui";

export function App() {
  const session = useSession();
  const { pathname } = useLocation();
  useEffect(() => {
    window.scrollTo(0, 0);
  }, [pathname]);

  // Needs no session, and works if someone else is signed in on this browser.
  if (pathname === "/set-password") return <SetPassword />;
  if (session.isPending) return <Loading />;
  if (session.isError) return <div className="center"><ErrorNote error={session.error} /></div>;
  if (!session.data) {
    return (
      <Routes>
        <Route path="/forgot-password" element={<ForgotPassword />} />
        <Route path="*" element={<SignIn />} />
      </Routes>
    );
  }
  const me = session.data;
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<MyActions />} />
        <Route path="proposals" element={<ProposalList />} />
        <Route path="applications" element={<Applications />} />
        <Route path="applications/:id" element={<ApplicationPage />} />
        <Route path="applications/:applicationId/new" element={<ProposalForm key="new" />} />
        <Route path="proposals/new" element={<Navigate to="/applications" replace />} />
        <Route path="proposals/:id" element={<ProposalPage />} />
        <Route path="proposals/:id/edit" element={<ProposalForm key="edit" />} />
        {me.is_governance_admin && <Route path="lists" element={<Lists />} />}
        {me.is_cio_team && <Route path="ai-models" element={<AIModels />} />}
        {me.is_system_admin && <Route path="people" element={<People />} />}
        {(me.is_system_admin || me.is_governance_admin) && <Route path="audit" element={<AuditLog />} />}
        <Route path="forgot-password" element={<Navigate to="/" replace />} />
        <Route path="*" element={<Empty title="Page not found"><Link to="/">Go to my actions</Link></Empty>} />
      </Route>
    </Routes>
  );
}

function Layout() {
  const me = useMe();
  const setMe = useSetMe();
  const actions = useQuery({ queryKey: ["my-actions"], queryFn: () => api<ActionItem[]>("my-actions") });
  const count = actions.data?.length ?? 0;

  return (
    <div className="shell">
      <a className="skip" href="#main">Skip to content</a>
      <header className="topbar">
        <Link to="/" className="brand">AI Governance</Link>
        <nav aria-label="Main">
          <NavLink to="/" end>My actions{count > 0 && <span className="count">{count}</span>}</NavLink>
          <NavLink to="/applications">Applications</NavLink>
          <NavLink to="/proposals">All proposals</NavLink>
          {me.is_governance_admin && <NavLink to="/lists">Lists</NavLink>}
          {me.is_cio_team && <NavLink to="/ai-models">AI models</NavLink>}
          {me.is_system_admin && <NavLink to="/people">People</NavLink>}
          {(me.is_system_admin || me.is_governance_admin) && <NavLink to="/audit">Audit log</NavLink>}
        </nav>
        <div className="account">
          <span title={me.email}>{me.full_name}</span>
          <button
            className="link"
            onClick={async () => {
              await api("auth/logout", "POST").catch(() => undefined);
              setMe(null);
            }}
          >
            Sign out
          </button>
        </div>
      </header>
      <main id="main"><Outlet /></main>
    </div>
  );
}
