import { useState } from "react";
import { day, type Score } from "../api";
import { useLoad } from "../useLoad";

const FOUND = "Found in 200";
const METRICS: Record<string, string> = {
  "MAP@12": "Rewards putting real purchases near the top of a list of 12. This is the main score.",
  "Recall@10": "The share of a customer's real purchases that appear in the first 10.",
  "NDCG@10": "Like recall, but a purchase counts for more the higher it is placed.",
  [FOUND]: "The share of a customer's real purchases among the 200 candidates that the ranking model gets to order. \"Only\" rows show one source by itself.",
};
const GROUP_ORDER = ["all", "new customers", "returning customers"];
const first = (name: string) => name.charAt(0).toUpperCase() + name.slice(1);

export function Evaluation() {
  const { data, error } = useLoad<Score[]>("/staff/evaluations");
  const [wantedSet, setSet] = useState("");
  const [metric, setMetric] = useState("MAP@12");
  const [group, setGroup] = useState("all");
  if (error) return <p className="notice" role="alert">{error}</p>;
  if (!data) return null;
  if (!data.length) {
    return <><h1>Evaluation</h1><p className="notice">No scores yet. Run <code>python -m stylerank evaluate</code> to add them.</p></>;
  }
  const sets = [...new Set(data.map((s) => s.test_set))];
  const testSet = sets.includes(wantedSet) ? wantedSet : sets[0];
  const inSet = data.filter((s) => s.test_set === testSet);
  const groups = [...new Set(inSet.map((s) => s.customer_group))]
    .sort((a, b) => (GROUP_ORDER.indexOf(a) + 99) % 99 - (GROUP_ORDER.indexOf(b) + 99) % 99 || a.localeCompare(b));
  const chosenGroup = groups.includes(group) ? group : "all";
  const scores = inSet.filter((s) => s.customer_group === chosenGroup && s.metric === metric);
  const gains = inSet.filter((s) => s.customer_group === chosenGroup && s.metric.startsWith(`${metric} gain over `));

  const select = (label: string, value: string, options: string[], change: (value: string) => void) => (
    <label>{label}
      <select value={value} onChange={(event) => change(event.target.value)}>
        {options.map((option) => <option key={option} value={option}>{first(option)}</option>)}
      </select>
    </label>
  );
  return (
    <div className="evaluation">
      <h1>Evaluation</h1>
      <div className="filters">
        {select("Test set", testSet, sets, setSet)}
        {select("Score", metric, Object.keys(METRICS), setMetric)}
        {select("Customers", chosenGroup, groups, setGroup)}
      </div>
      {testSet.startsWith("MADE-UP") && (
        <p className="warning">These scores come from made-up data. They show that the scoring works, not which model is better.</p>
      )}
      {scores.length > 0 && (
        <p>{METRICS[metric]} Based on {scores[0].customers.toLocaleString("en")} customers who bought something that week, scored on {day(scores[0].run_at)}.</p>
      )}
      <Intervals title={`${metric} by model`} scores={scores} />
      {gains.length > 0 && (
        <>
          <Intervals title={`Gain over ${gains[0].metric.split(" gain over ")[1]}`} scores={gains} signed />
          <p className="hint">If a line crosses zero, the difference may be chance.</p>
        </>
      )}
    </div>
  );
}

/** A dot for each average and a line for its 95% interval, beside the exact numbers. */
function Intervals({ title, scores, signed }: { title: string; scores: Score[]; signed?: boolean }) {
  const low = Math.min(0, ...scores.map((s) => s.low));
  const high = Math.max(0, ...scores.map((s) => s.high));
  const place = (value: number) => `${high > low ? ((value - low) / (high - low)) * 100 : 0}%`;
  const number = (value: number) => (signed && value > 0 ? "+" : "") + value.toFixed(4).replace("-", "\u2212");
  return (
    <div className="scroll">
      <table className="intervals">
        <caption>{title}</caption>
        <thead><tr><th>Model</th><th>Average</th><th>95% interval</th><th><span className="unseen">Chart</span></th></tr></thead>
        <tbody>
          {scores.map((s) => (
            <tr key={s.model}>
              <td>{s.model}</td>
              <td>{number(s.value)}</td>
              <td>{number(s.low)} to {number(s.high)}</td>
              <td className="plot" aria-hidden="true">
                <span>
                  <i className="zero" style={{ left: place(0) }} />
                  <i className="range" style={{ left: place(s.low), right: `calc(100% - ${place(s.high)})` }} />
                  <i className="mean" style={{ left: place(s.value) }} />
                </span>
              </td>
            </tr>
          ))}
        </tbody>
        <tfoot><tr><td colSpan={3} /><td className="plot scale" aria-hidden="true"><span>
          {low < 0 && <b style={{ left: 0 }}>{number(low)}</b>}
          <b style={{ left: place(0) }}>0</b>
          {high > 0 && <b style={{ left: "100%" }}>{number(high)}</b>}
        </span></td></tr></tfoot>
      </table>
    </div>
  );
}
