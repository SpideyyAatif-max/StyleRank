import { useState, type FormEvent } from "react";
import type { ReactNode } from "react";
import { Navigate, useSearchParams } from "react-router";
import { Garment } from "../Garment";
import { api, message, type User } from "../api";
import { useSession } from "../session";

const Page = ({ children }: { children: ReactNode }) => (
  <div className="door">
    {children}
    <div className="door-rail" aria-hidden="true">
      <Garment hung look={{ name: "Belted coat", type: "Coat", colour: "Greenish Khaki", pattern: "Solid" }} />
      <Garment hung look={{ name: "Shirt dress", type: "Dress", colour: "Off White", pattern: "Stripe" }} />
      <Garment hung look={{ name: "Chunky sweater", type: "Sweater", colour: "Orange", pattern: "Solid" }} />
    </div>
  </div>
);

export function SignIn() {
  const { user, ready, site, setUser } = useSession();
  const [params] = useSearchParams();
  const [joining, setJoining] = useState(false);
  const [staff, setStaff] = useState(false);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);

  // Only follow addresses inside this site.
  const wanted = params.get("next") ?? "/";
  const next = /^\/(?![/\\])/.test(wanted) ? wanted : "/";
  if (ready && user) return <Navigate to={next} replace />;

  async function send(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setProblem("");
    try {
      setUser(await api<User>(joining ? "/register" : "/login", "POST", { email, password }));
    } catch (reason) {
      setProblem(message(reason));
      setBusy(false);
    }
  }
  async function look() {
    setBusy(true);
    setProblem("");
    try {
      setUser(await api<User>("/demo", "POST"));
    } catch (reason) {
      setProblem(message(reason));
      setBusy(false);
    }
  }
  if (site.demo_accounts && !staff) {
    return (
      <Page><div className="sign-in">
        <h1>Look around with a demo account</h1>
        <p>You get the purchases of an invented shopper, so you can see personal picks at once. There is nothing to fill in, and the account is deleted after two days.</p>
        <p className="bad" role="alert">{problem}</p>
        <button onClick={look} disabled={busy}>Start with a demo account</button>
        <button type="button" className="plain" onClick={() => { setStaff(true); setProblem(""); }}>Staff sign-in</button>
      </div></Page>
    );
  }
  return (
    <Page><form className="sign-in" onSubmit={send}>
      <h1>{joining ? "Create an account" : "Sign in"}</h1>
      <label>Email
        <input type="email" required maxLength={254} autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} />
      </label>
      <label>Password
        <input type="password" required minLength={joining ? 10 : 1} maxLength={128} value={password}
               autoComplete={joining ? "new-password" : "current-password"} onChange={(e) => setPassword(e.target.value)} />
        {joining && <span className="hint">10 characters or more</span>}
      </label>
      <p className="bad" role="alert">{problem}</p>
      <button disabled={busy}>{joining ? "Create account" : "Sign in"}</button>
      {!site.demo_accounts && (
        <button type="button" className="plain" onClick={() => { setJoining(!joining); setProblem(""); }}>
          {joining ? "I already have an account" : "I need an account"}
        </button>
      )}
    </form></Page>
  );
}
