import { useEffect, useState, type FormEvent } from "react";
import { api, day, message, points, type StockDetails } from "../api";
import { useLoad } from "../useLoad";

/** For merchandisers and admins: change the price and stock of one article. */
export function StockEditor({ id, onSaved }: { id: number; onSaved: () => void }) {
  const { data, error, replace } = useLoad<StockDetails>(`/staff/articles/${id}`);
  const [price, setPrice] = useState("");
  const [stock, setStock] = useState("");
  const [note, setNote] = useState("");
  useEffect(() => {
    if (data) {
      setPrice(String(Number((data.price * 1000).toFixed(5))));
      setStock(String(data.stock));
    }
  }, [data]);
  if (error) return <p className="notice" role="alert">{error}</p>;
  if (!data) return null;

  async function save(event: FormEvent) {
    event.preventDefault();
    try {
      replace(await api<StockDetails>(`/staff/articles/${id}`, "PATCH",
        { price: (Number(price) / 1000).toFixed(8), stock: Number(stock) }));
      setNote("Changes saved.");
      onSaved();
    } catch (problem) {
      setNote(message(problem));
    }
  }
  return (
    <form className="staff" onSubmit={save}>
      <h2>Price and stock</h2>
      <label>Price in points
        <input type="number" min="0.00001" step="any" required value={price} onChange={(e) => setPrice(e.target.value)} />
      </label>
      <label>Units in stock
        <input type="number" min="0" max="1000000" step="1" required value={stock} onChange={(e) => setStock(e.target.value)} />
      </label>
      <button>Save changes</button>
      <p role="status">{note}</p>
      <h3>Past prices</h3>
      <ul>{data.price_history.map((p) => <li key={p.valid_from}>{points(p.price)} from {day(p.valid_from)}</li>)}</ul>
    </form>
  );
}
