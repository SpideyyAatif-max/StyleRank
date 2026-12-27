import { useState } from "react";
import { Link, useNavigate } from "react-router";
import { api, message, points, type Cart, type Order } from "../api";
import { useSession } from "../session";
import { Swatch } from "../Swatch";
import { useLoad } from "../useLoad";

export function CartView() {
  const { cartChanged } = useSession();
  const navigate = useNavigate();
  const { data: cart, error, replace } = useLoad<Cart>("/cart");
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  if (error) return <p className="notice" role="alert">{error}</p>;
  if (!cart) return null;

  function show(next: Cart) {
    replace(next);
    cartChanged(next);
  }
  async function change(id: number, quantity: number) {
    setBusy(true);
    setProblem("");
    try {
      show(quantity ? await api<Cart>(`/cart/${id}`, "PUT", { quantity }) : await api<Cart>(`/cart/${id}`, "DELETE"));
    } catch (reason) {
      setProblem(message(reason));
    }
    setBusy(false);
  }
  async function order() {
    setBusy(true);
    setProblem("");
    try {
      const placed = await api<Order>("/orders", "POST");
      cartChanged({ items: [], total: 0, can_order: false });
      navigate("/orders", { state: { placed: placed.order_id } });
    } catch (reason) {
      setProblem(message(reason));
      await api<Cart>("/cart").then(show).catch(() => {});
      setBusy(false);
    }
  }
  if (!cart.items.length) {
    return <><h1>Cart</h1><p className="notice">Your cart is empty. <Link to="/">Find something to wear</Link></p></>;
  }
  return (
    <>
      <h1>Cart</h1>
      <ul className="lines">
        {cart.items.map((item) => (
          <li key={item.article_id}>
            <Swatch small colour={item.colour} pattern={item.pattern} />
            <div>
              <Link to={`/articles/${item.article_id}`}>{item.name}</Link>
              <span>{item.colour}</span>
              {!item.available && (
                <span className="bad">{item.in_stock ? `Only ${item.only_left ?? "a few"} left. Lower the quantity.` : "Sold out. Remove it to order the rest."}</span>
              )}
            </div>
            <label>
              <span className="unseen">Quantity of {item.name}, {item.colour}</span>
              <select value={item.quantity} disabled={busy} onChange={(e) => change(item.article_id, Number(e.target.value))}>
                {Array.from({ length: 20 }, (_, n) => <option key={n}>{n + 1}</option>)}
              </select>
            </label>
            <span className="price">{points(item.price * item.quantity)}</span>
            <button className="plain" disabled={busy} onClick={() => change(item.article_id, 0)}
                    aria-label={`Remove ${item.name}, ${item.colour}`}>Remove</button>
          </li>
        ))}
      </ul>
      <p className="bad" role="alert">{problem}</p>
      <div className="total">
        <strong>Total {points(cart.total)}</strong>
        <button disabled={busy || !cart.can_order} onClick={order}>Place order</button>
      </div>
    </>
  );
}
