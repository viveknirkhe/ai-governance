import { useMutation } from "@tanstack/react-query";
import { type ReactNode, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, fieldError } from "../api";
import { useSession, useSetMe } from "../auth";
import type { Account } from "../types";
import { ErrorNote, Field } from "../ui";

function Card({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="center">
      <div className="signin">
        <p className="brand">AI Governance</p>
        <h1>{title}</h1>
        {children}
      </div>
    </div>
  );
}

export function SignIn() {
  const setMe = useSetMe();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const login = useMutation({
    mutationFn: () => api<{ user: Account }>("auth/login", "POST", { email, password }),
    onSuccess: (data) => setMe(data.user),
  });
  return (
    <Card title="Sign in">
      <form onSubmit={(e) => { e.preventDefault(); login.mutate(); }}>
        <ErrorNote error={login.error} />
        <Field label="Work email">
          <input type="email" autoComplete="username" required autoFocus value={email}
            onChange={(e) => setEmail(e.target.value)} />
        </Field>
        <Field label="Password">
          <input type="password" autoComplete="current-password" required value={password}
            onChange={(e) => setPassword(e.target.value)} />
        </Field>
        <button className="primary wide" disabled={login.isPending}>Sign in</button>
      </form>
      <p className="muted">
        <Link to="/forgot-password">Forgot your password?</Link><br />
        Need access? Ask an administrator of your organization to add you.
      </p>
    </Card>
  );
}

export function ForgotPassword() {
  const [email, setEmail] = useState("");
  const send = useMutation({
    mutationFn: () => api<{ detail: string }>("auth/forgot-password", "POST", { email }),
  });
  return (
    <Card title="Reset your password">
      {send.isSuccess ? (
        <p role="status">{send.data.detail}</p>
      ) : (
        <form onSubmit={(e) => { e.preventDefault(); send.mutate(); }}>
          <ErrorNote error={send.error} />
          <Field label="Work email">
            <input type="email" autoComplete="username" required autoFocus value={email}
              onChange={(e) => setEmail(e.target.value)} />
          </Field>
          <button className="primary wide" disabled={send.isPending}>Email me a link</button>
        </form>
      )}
      <p className="muted"><Link to="/">Back to sign in</Link></p>
    </Card>
  );
}

export function SetPassword() {
  useSession(); // also sets the CSRF cookie this form needs
  const setMe = useSetMe();
  const navigate = useNavigate();
  const [link] = useState(() => new URLSearchParams(window.location.hash.slice(1)));
  const [password, setPassword] = useState("");
  const save = useMutation({
    mutationFn: () =>
      api<{ user: Account }>("auth/set-password", "POST", { uid: link.get("uid"), token: link.get("token"), password }),
    onSuccess: (data) => {
      setMe(data.user);
      navigate("/", { replace: true });
    },
  });
  if (!link.get("uid") || !link.get("token")) {
    return (
      <Card title="This link is incomplete">
        <p>Open the link from your email again, or <Link to="/forgot-password">ask for a new one</Link>.</p>
      </Card>
    );
  }
  return (
    <Card title="Choose a password">
      <form onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
        <ErrorNote error={save.error} />
        <Field label="New password" hint="At least 12 characters" error={fieldError(save.error, "password")}>
          <input type="password" autoComplete="new-password" required minLength={12} autoFocus value={password}
            onChange={(e) => setPassword(e.target.value)} />
        </Field>
        <button className="primary wide" disabled={save.isPending}>Save and sign in</button>
      </form>
      {save.isError && <p className="muted"><Link to="/forgot-password">Ask for a new link</Link></p>}
    </Card>
  );
}
