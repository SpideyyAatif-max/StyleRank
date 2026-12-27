import { useEffect, type ReactNode } from "react";
import { Link, Navigate, NavLink, Route, Routes, useLocation, useNavigate } from "react-router";
import { api, type Role } from "./api";
import { Assistant } from "./pages/Assistant";
import { Accounts } from "./pages/Accounts";
import { ArticleView } from "./pages/ArticleView";
import { CartView } from "./pages/CartView";
import { Evaluation } from "./pages/Evaluation";
import { Home } from "./pages/Home";
import { HowItWorks } from "./pages/HowItWorks";
import { Orders } from "./pages/Orders";
import { Rate } from "./pages/Rate";
import { Shop } from "./pages/Shop";
import { SignIn } from "./pages/SignIn";
import { useSession } from "./session";

/** Three hangers, the first one ahead of the rest. */
const Mark = () => (
  <svg viewBox="0 0 34 26" aria-hidden="true"><path d="M2 5H32M8 5v13M17 5v9M26 5v6" /></svg>
);

function Header() {
  const { user, ready, cartCount, setUser } = useSession();
  const navigate = useNavigate();
  async function signOut() {
    await api("/logout", "POST").catch(() => {});
    setUser(null);
    navigate("/");
  }
  return (
    <header className="top"><div>
      <Link to="/" className="brand" aria-label="StyleRank, home"><Mark />StyleRank</Link>
      <nav aria-label="Main">
        <NavLink to="/shop">Shop</NavLink>
        <NavLink to="/assistant">Assistant</NavLink>
        <NavLink to="/how-it-works">How it works</NavLink>
        {user && <NavLink to="/orders">Orders</NavLink>}
        {(user?.role === "analyst" || user?.role === "admin") && <NavLink to="/evaluation">Evaluation</NavLink>}
        {(user?.role === "analyst" || user?.role === "admin") && <NavLink to="/rate">Rate</NavLink>}
        {user?.role === "admin" && <NavLink to="/accounts">Accounts</NavLink>}
        {user && <NavLink to="/cart">Cart{cartCount > 0 && ` (${cartCount})`}</NavLink>}
      </nav>
      {ready && (user ? (
        <div className="who">
          <span title={user.email}>{user.email.endsWith("@demo.invalid") ? "Demo account" : user.email}</span>
          <button className="plain" onClick={signOut}>Sign out</button>
        </div>
      ) : <Link className="button quiet" to="/sign-in">Sign in</Link>)}
    </div></header>
  );
}

function Private({ roles, children }: { roles?: Role[]; children: ReactNode }) {
  const { user, ready } = useSession();
  const { pathname, search } = useLocation();
  if (!ready) return null;
  if (!user) return <Navigate to={`/sign-in?next=${encodeURIComponent(pathname + search)}`} replace />;
  if (roles && !roles.includes(user.role)) return <p className="notice">Your account does not have access to this page.</p>;
  return children;
}

export function App() {
  const { pathname } = useLocation();
  const { site } = useSession();
  useEffect(() => {
    window.scrollTo(0, 0);
  }, [pathname]);
  return (
    <>
      <Header />
      <main>
        <Routes>
          <Route path="/" element={<Home />} />
          <Route path="/shop" element={<Shop />} />
          <Route path="/how-it-works" element={<HowItWorks />} />
          <Route path="/articles/:id" element={<ArticleView />} />
          <Route path="/sign-in" element={<SignIn />} />
          <Route path="/assistant" element={<Private><Assistant /></Private>} />
          <Route path="/assistant/:id" element={<Private><Assistant /></Private>} />
          <Route path="/cart" element={<Private><CartView /></Private>} />
          <Route path="/orders" element={<Private><Orders /></Private>} />
          <Route path="/accounts" element={<Private roles={["admin"]}><Accounts /></Private>} />
          <Route path="/evaluation" element={<Private roles={["analyst", "admin"]}><Evaluation /></Private>} />
          <Route path="/rate" element={<Private roles={["analyst", "admin"]}><Rate /></Private>} />
          <Route path="*" element={<p className="notice">There is no page here. <Link to="/shop">Go to the shop</Link></p>} />
        </Routes>
      </main>
      <footer><div>
        {site.invented
          ? "This is a portfolio project. Every product, price and shopper in it is invented, and nothing is sold. Demo accounts are deleted after two days."
          : "Prices are in points, because the source data hides real money values. Stock levels are made up. This is a personal project, so nothing is really sold."}
        {site.online_model && " What you type to the assistant is sent to Google, so leave out anything private."}
      </div></footer>
    </>
  );
}
