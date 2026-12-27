import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api, type Cart, type Site, type User } from "./api";

type Session = {
  user: User | null;
  ready: boolean;
  site: Site;
  cartCount: number;
  setUser: (user: User | null) => void;
  cartChanged: (cart: Cart) => void;
};
const LOCAL: Site = { demo_accounts: false, invented: false, online_model: false };
const Context = createContext<Session | null>(null);

export function SessionProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [ready, setReady] = useState(false);
  const [site, setSite] = useState(LOCAL);
  const [cartCount, setCartCount] = useState(0);
  const cartChanged = useCallback(
    (cart: Cart) => setCartCount(cart.items.reduce((sum, item) => sum + item.quantity, 0)), []);

  useEffect(() => {
    api<User>("/me").then(setUser).catch(() => setUser(null)).finally(() => setReady(true));
    api<Site>("/site").then(setSite).catch(() => {});
  }, []);
  useEffect(() => {
    if (user) api<Cart>("/cart").then(cartChanged).catch(() => {});
    else setCartCount(0);
  }, [user, cartChanged]);

  return <Context value={{ user, ready, site, cartCount, setUser, cartChanged }}>{children}</Context>;
}

export function useSession() {
  const session = useContext(Context);
  if (!session) throw new Error("useSession needs SessionProvider around it");
  return session;
}
