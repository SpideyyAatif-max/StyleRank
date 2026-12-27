import { Link, useLocation } from "react-router";
import { day, points, type Order } from "../api";
import { useLoad } from "../useLoad";

export function Orders() {
  const placed = (useLocation().state as { placed?: number } | null)?.placed;
  const { data, error } = useLoad<Order[]>("/orders");
  if (error) return <p className="notice" role="alert">{error}</p>;
  if (!data) return null;
  return (
    <>
      <h1>Orders</h1>
      {placed && <p className="good" role="status">Order {placed} is placed.</p>}
      {!data.length && <p className="notice">You have no orders yet. <Link to="/shop">Go to the shop</Link></p>}
      {data.map((order) => (
        <section key={order.order_id} className="order">
          <h2>Order {order.order_id}</h2>
          <p>{day(order.placed_at)}, {order.status}</p>
          <ul>
            {order.items.map((item) => (
              <li key={item.article_id}>
                <Link to={`/articles/${item.article_id}`}>{item.name}, {item.colour}</Link>
                <span>{item.quantity} × {points(item.price)}</span>
              </li>
            ))}
          </ul>
          <strong>Total {points(order.total)}</strong>
        </section>
      ))}
    </>
  );
}
