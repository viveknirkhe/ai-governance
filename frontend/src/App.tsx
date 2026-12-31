import { useQuery } from "@tanstack/react-query";
import { useEffect } from "react";
import { Link, Navigate, NavLink, Outlet, Route, Routes, useLocation } from "react-router-dom";
import { api, organizationId } from "./api";
import { useMe, useSession, useSetMe } from "./auth";
import { AIModels } from "./pages/AIModels";
import { ApplicationPage, Applications } from "./pages/Applications";
import { AuditLog } from "./pages/AuditLog";
import { Lists } from "./pages/Lists";
import { MyActions } from "./pages/MyActions";
import { People } from "./pages/People";
import { Platform } from "./pages/Platform";
import { Register } from "./pages/Register";
import { ProposalForm } from "./pages/ProposalForm";
import { ProposalList } from "./pages/ProposalList";
import { ProposalPage } from "./pages/ProposalPage";
import { ForgotPassword, SetPassword, SignIn } from "./pages/SignIn";
import { TrustBar } from "./pages/TrustBar";
import type { ActionItem, Organization } from "./types";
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
  return <SignedIn />;
}

const LAST_ORGANIZATION = "organization";

function SignedIn() {
  const me = useMe();
  const setMe = useSetMe();
  const { pathname } = useLocation();
  const current = me.organizations.find((o) => o.id === organizationId);
  const platform = organizationId === null && pathname === "/platform" && me.is_platform_operator;

  useEffect(() => {
    if (current) {
      localStorage.setItem(LAST_ORGANIZATION, String(current.id));
      return;
    }
    if (organizationId !== null || platform) return;
    // No organization in the address, so go to the one used last.
    const last = Number(localStorage.getItem(LAST_ORGANIZATION));
    const next = me.organizations.find((o) => o.id === last) ?? me.organizations[0];
    if (next) window.location.replace(`/o/${next.id}${pathname}`);
    else if (me.is_platform_operator) window.location.replace("/platform");
  }, [current, platform, me, pathname]);

  if (platform) {
    return (
      <Routes>
        <Route element={<Layout />}>
          <Route path="platform" element={<Platform />} />
        </Route>
      </Routes>
    );
  }
  // An operator can look after the people of an organization they don't belong to, and nothing else in it.
  if (!current && organizationId !== null && me.is_platform_operator) {
    return (
      <Routes>
        <Route element={<Layout />}>
          <Route path="people" element={<People />} />
          <Route path="*" element={<Navigate to="/people" replace />} />
        </Route>
      </Routes>
    );
  }
  if (!current) {
    if (organizationId === null && (me.organizations.length > 0 || me.is_platform_operator)) return <Loading />;
    return (
      <div className="center">
        <Empty title={organizationId === null ? "You're not in an organization" : "You don't have access to this organization"}>
          {me.organizations.length > 0
            ? <a href="/">Go to your organization</a>
            : "Ask an administrator of your organization to add you."}{" "}
          <button className="link" onClick={async () => {
            await api("auth/logout", "POST").catch(() => undefined);
            setMe(null);
          }}>Sign out</button>
        </Empty>
      </div>
    );
  }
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
        <Route path="trust-bar" element={<TrustBar />} />
        {(me.is_admin || me.is_manager || me.is_cio) && <Route path="register" element={<Register />} />}
        {me.is_manager && <Route path="lists" element={<Lists />} />}
        {me.is_cio && <Route path="ai-models" element={<AIModels />} />}
        {(me.is_admin || me.is_platform_operator) && <Route path="people" element={<People />} />}
        {(me.is_admin || me.is_manager) && <Route path="audit" element={<AuditLog />} />}
        <Route path="forgot-password" element={<Navigate to="/" replace />} />
        <Route path="*" element={<Empty title="Page not found"><Link to="/">Go to my actions</Link></Empty>} />
      </Route>
    </Routes>
  );
}

function Layout() {
  const me = useMe();
  const setMe = useSetMe();
  const current = me.organizations.find((o) => o.id === organizationId);
  const actions = useQuery({
    queryKey: ["my-actions"],
    queryFn: () => api<ActionItem[]>("my-actions"),
    enabled: !!current,
  });
  const count = actions.data?.length ?? 0;
  const visiting = !current && organizationId !== null && me.is_platform_operator;
  const organizations = useQuery({
    queryKey: ["organizations"],
    queryFn: () => api<Organization[]>("platform/organizations"),
    enabled: visiting,
  });
  const visited = visiting ? organizations.data?.find((o) => o.id === organizationId) : undefined;

  return (
    <div className="shell">
      <a className="skip" href="#main">Skip to content</a>
      <header className="topbar">
        <Link to="/" className="brand">AI Governance</Link>
        <nav aria-label="Main">
          {current && <>
          <NavLink to="/" end>My actions{count > 0 && <span className="count">{count}</span>}</NavLink>
          <NavLink to="/applications">Applications</NavLink>
          <NavLink to="/proposals">All proposals</NavLink>
          <NavLink to="/trust-bar">Trust bar</NavLink>
          {(me.is_admin || me.is_manager || me.is_cio) && <NavLink to="/register">AI register</NavLink>}
          {me.is_manager && <NavLink to="/lists">Lists</NavLink>}
          {me.is_cio && <NavLink to="/ai-models">AI models</NavLink>}
          {me.is_admin && <NavLink to="/people">People</NavLink>}
          {(me.is_admin || me.is_manager) && <NavLink to="/audit">Audit log</NavLink>}
          </>}
          {visiting && <NavLink to="/people">People</NavLink>}
          {current && !me.is_admin && me.is_platform_operator && <NavLink to="/people">People</NavLink>}
          {/* A plain link: the platform pages are outside every organization. */}
          {me.is_platform_operator && <a href="/platform">Organizations</a>}
        </nav>
        <div className="account">
          {visited && <span>{visited.name}</span>}
          {current && me.organizations.length === 1 && <span>{current.name}</span>}
          {(me.organizations.length > 1 || (!current && me.organizations.length > 0)) && (
            <select aria-label="Organization" value={current?.id ?? ""}
              onChange={(e) => window.location.assign(`/o/${e.target.value}/`)}>
              {!current && <option value="">Go to an organization</option>}
              {me.organizations.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
            </select>
          )}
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
