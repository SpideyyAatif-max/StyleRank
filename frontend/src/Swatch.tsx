import type { CSSProperties } from "react";

// H&M colour names are a base colour plus words such as Light, Dark or Greyish.
const BASE: [string, string][] = [
  ["off white", "#f3efe4"], ["white", "#fbfbf8"], ["black", "#22232a"], ["khaki", "#7d7a4f"], ["beige", "#d3bd9b"],
  ["turquoise", "#3aa7a3"], ["pink", "#e48fa8"], ["orange", "#df7a33"], ["yellow", "#e9c440"], ["purple", "#7a5799"],
  ["gold", "#bf9b45"], ["silver", "#b5bac0"], ["bronze", "#9a6a43"], ["copper", "#9a6a43"], ["brown", "#77543b"],
  ["blue", "#3f66a8"], ["green", "#4b8a5d"], ["red", "#b8353c"], ["grey", "#8f949a"],
];

export function colourOf(name: string): string {
  const words = name.toLowerCase();
  const base = BASE.find(([key]) => words.includes(key))?.[1] ?? "#a9b1b3";
  if (words.includes("light")) return `color-mix(in oklab, ${base} 55%, white)`;
  if (words.includes("dark")) return `color-mix(in oklab, ${base} 60%, #14151c)`;
  return base;
}

function weaveOf(pattern: string): string {
  const words = pattern.toLowerCase();
  if (words.includes("stripe")) return "stripe";
  if (words.includes("check")) return "check";
  if (words.includes("dot")) return "dot";
  if (/all over|print|lace|jacquard|embroidery|mixed/.test(words)) return "print";
  return "plain";
}

/** A pinked fabric sample in the article's own colour and pattern. It stands in until photos arrive. */
export function Swatch({ colour, pattern, small }: { colour: string; pattern: string; small?: boolean }) {
  return (
    <span className={small ? "swatch swatch-small" : "swatch"} aria-hidden="true">
      <span className={`cloth weave-${weaveOf(pattern)}`} style={{ "--cloth": colourOf(colour) } as CSSProperties} />
    </span>
  );
}
