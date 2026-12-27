import { Link } from "react-router";
import { Garment, type Look } from "../Garment";
import { useSession } from "../session";

// Measured on real H&M purchases, 16 to 22 September 2020, 5,052 customers. See docs/REPORT.md. Never fill these from the invented shop.
const SCORES = [
  { name: "StyleRank’s ranking model", value: 0.036, low: 0.0325, high: 0.0399 },
  { name: "What the customer bought in the last 90 days", value: 0.0248, low: 0.0217, high: 0.0279 },
  { name: "Best sellers of the last 7 days", value: 0.009, low: 0.0074, high: 0.0107 },
];
const LONGEST = 0.042;
const at = (value: number) => `${(value / LONGEST) * 100}%`;

const TYPES = ["T-shirt", "Dress", "Trousers", "Shirt", "Sweater", "Skirt", "Jacket", "Shorts", "Blouse", "Coat", "Hoodie", "Blazer", "Cardigan"];
const COLOURS = ["Blue", "Off White", "Dark Red", "Green", "Beige", "Black", "Light Blue", "Orange", "Grey", "Pink", "Greenish Khaki"];
const PATTERNS = ["Solid", "Solid", "Stripe", "Solid", "Solid", "Dot", "Solid", "Check"];
const some = (count: number, first = 0): Look[] => Array.from({ length: count }, (_, n) => {
  const type = TYPES[(n * 5 + first) % TYPES.length];
  return { name: type, type, colour: COLOURS[(n * 7 + first) % COLOURS.length], pattern: PATTERNS[(n * 3 + first) % PATTERNS.length] };
});

export function HowItWorks() {
  const { site } = useSession();
  return (
    <div className="story">
      <header>
        <h1>From 105,542 pieces to the 12 on your rail</h1>
        <p className="lead">A shop has far more clothes than anyone will scroll through. StyleRank decides which few to show each person, and in what order. This is how, and how well it does.</p>
      </header>

      <ol className="funnel">
        <li>
          <div className="crowd crowd-all" aria-hidden="true">{some(52).map((look, n) => <Garment key={n} look={look} />)}</div>
          <div><h2>Read the history</h2>
            <p>The model was built on 2.3 million real H&amp;M purchases by 100,000 customers over two years. The catalogue held 105,542 articles.</p></div>
        </li>
        <li>
          <div className="crowd crowd-some" aria-hidden="true">{some(18, 3).map((look, n) => <Garment key={n} look={look} />)}</div>
          <div><h2>Shortlist 200 per customer</h2>
            <p>Six sources each suggest articles: things bought before, their other colours, things often bought together, best sellers in favourite departments, best sellers in the age group, and best sellers overall.</p></div>
        </li>
        <li>
          <div className="crowd crowd-few" aria-hidden="true">{some(5, 6).map((look, n) => <Garment key={n} look={look} hung />)}</div>
          <div><h2>Rank them, then check the stock</h2>
            <p>A LightGBM model puts the 200 in order using 27 facts, such as days since the last purchase and price compared with what the customer usually pays. Sold-out pieces and second colours of the same product drop out. The first 12 go on the rail.</p></div>
        </li>
      </ol>

      <section className="result">
        <h2>45% more accurate than a simple rule</h2>
        <p>The model was scored once, on a week of purchases it had never seen: 5,052 real customers, 16 to 22 September 2020. The score is MAP@12, which rewards putting what people really bought near the top of a list of 12.</p>
        <table className="bars">
          <thead className="unseen"><tr><th>Method</th><th>MAP@12</th><th>95% interval</th></tr></thead>
          <tbody>
            {SCORES.map(({ name, value, low, high }, n) => (
              <tr key={name} className={n ? "" : "ours"}>
                <th scope="row">{name}</th>
                <td className="bar"><i style={{ width: at(value) }} /><u style={{ left: at(low), width: at(high - low) }} /><b style={{ left: at(high) }}>{value.toFixed(4)}</b></td>
                <td className="unseen">{low} to {high}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="hint">The thin lines are 95% intervals: how far each score could move by chance. The scores look small because guessing the exact article and colour out of 105,542 is hard.</p>
      </section>

      <div className="pair">
        <section>
          <h2>An assistant that can’t make things up</h2>
          <p>It turns a request into plain limits such as type, colour, price and what to avoid. The database then picks the articles, and code checks every reason before it is shown.</p>
          <p>In 100 scripted chats, 25 of them tricks, it suggested 550 articles. All of them were in the shop and in stock, and none was invented.</p>
          <p><Link to="/assistant">Ask it something</Link></p>
        </section>
        <section>
          <h2>A database that won’t oversell</h2>
          <p>PostgreSQL keeps the rules itself. Stock can’t go below zero, and a shopper can only read their own cart and orders. Similar pieces are found with vector search: pgvector compares the product texts.</p>
          <p>In a rehearsal, 200 simulated shoppers ordered at the same moment and nothing was oversold. The same test without the protection oversold 1,950 units.</p>
        </section>
      </div>

      <section className="limits">
        <h2>What it does not do yet</h2>
        <ul>
          <li><strong>New customers get no benefit.</strong> With no past orders to learn from, best sellers did just as well, so that is what they see.</li>
          <li><strong>There are no photos.</strong> The clothes are drawn from each article’s type, colour, pattern and name.</li>
          <li><strong>{site.invented ? "This public shop is invented." : "Stock levels are made up."}</strong> {site.invented
            ? "H&M’s data may not be shared, so the products and shoppers here are made up. The scores above come from the real data."
            : "The data has none, and it hides real prices, so they are shown as points."}</li>
        </ul>
      </section>

      <section className="made-with">
        <h2>Built with</h2>
        <dl>
          <dt>Model</dt><dd>Python, LightGBM (LambdaRank), DuckDB, NumPy</dd>
          <dt>Database</dt><dd>PostgreSQL, pgvector, row-level security, 18 tables</dd>
          <dt>Shop</dt><dd>FastAPI, React, TypeScript, Vite, Docker</dd>
          <dt>Made by</dt><dd>Aatif Ali Khan, as a personal project</dd>
        </dl>
      </section>
    </div>
  );
}
