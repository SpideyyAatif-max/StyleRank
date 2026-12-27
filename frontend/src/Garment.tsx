import { useId, type CSSProperties, type ReactNode } from "react";

/**
 * Every article is drawn from its own data: the type gives the shape, the name gives the cut, and the colour and
 * pattern give the cloth. There are no photos in the project, so nothing here pretends to be one.
 */

// ---------------------------------------------------------------- colour

type RGB = [number, number, number];
// Colour names are a base colour plus words such as Light, Dark or Greyish.
const BASE: [string, RGB][] = [
  ["off white", [240, 234, 220]], ["white", [250, 250, 248]], ["black", [38, 38, 44]], ["khaki", [122, 118, 78]], ["beige", [208, 184, 148]],
  ["turquoise", [52, 158, 158]], ["pink", [226, 132, 160]], ["orange", [222, 116, 48]], ["yellow", [234, 190, 62]], ["purple", [118, 86, 152]],
  ["gold", [190, 154, 72]], ["silver", [182, 187, 193]], ["bronze", [152, 106, 68]], ["copper", [160, 100, 66]], ["brown", [118, 82, 58]],
  ["blue", [60, 100, 168]], ["green", [70, 134, 90]], ["red", [186, 50, 56]], ["grey", [142, 147, 153]],
];
const mix = (a: RGB, b: RGB, share: number) => a.map((v, n) => Math.round(v * (1 - share) + b[n] * share)) as RGB;
const css = ([r, g, b]: RGB) => `rgb(${r} ${g} ${b})`;
const light = ([r, g, b]: RGB) => (0.299 * r + 0.587 * g + 0.114 * b) / 255;

function cloth(name: string): RGB {
  const words = name.toLowerCase();
  const base = BASE.find(([key]) => words.includes(key))?.[1] ?? [172, 180, 184];
  if (words.includes("light")) return mix(base, [255, 255, 255], 0.48);
  if (words.includes("dark")) return mix(base, [20, 21, 34], 0.45);
  return base;
}
export const colourOf = (name: string) => css(cloth(name));

function weaveOf(pattern: string) {
  const words = pattern.toLowerCase();
  if (words.includes("stripe")) return "stripe";
  if (words.includes("check")) return "check";
  if (words.includes("dot")) return "dot";
  if (/all over|print|lace|jacquard|embroidery|mixed/.test(words)) return "print";
  return "plain";
}

// ---------------------------------------------------------------- shapes

type Seg = [number, number] | [number, number, number, number, number, number];
/** Draw the left half, from the top of the centre line to the bottom, and get the whole symmetrical outline. */
function whole(start: [number, number], ...segs: Seg[]): string {
  const flip = (x: number) => 200 - x;
  let path = `M${start}`, back = "", from: [number, number] = start;
  for (const s of segs) {
    if (s.length === 2) {
      path += `L${s}`;
      back = `L${flip(from[0])},${from[1]}` + back;
      from = s;
    } else {
      path += `C${s}`;
      back = `C${flip(s[2])},${s[3]} ${flip(s[0])},${s[1]} ${flip(from[0])},${from[1]}` + back;
      from = [s[4], s[5]];
    }
  }
  return path + back + "Z";
}
/** The same line on both sides. */
const both = (d: string): ReactNode => <><path d={d} /><path d={d} transform="translate(200) scale(-1 1)" /></>;
const buttons = (x: number, ys: number[], r = 2.3) => ys.map((y) => <circle key={y} cx={x} cy={y} r={r} className="button" />);
const ribs = (x1: number, x2: number, y1: number, y2: number, step = 5) =>
  Array.from({ length: Math.floor((x2 - x1) / step) }, (_, n) => `M${x1 + step * (n + 0.5)},${y1}V${y2}`).join("");

type Shape = {
  body: string;
  /** Parts in a second tone: the inside of a collar, a sole, a lining. */
  behind?: ReactNode;
  lines?: ReactNode;
  over?: ReactNode;
  knit?: boolean;
  /** How it is kept on the rail. */
  hang: "shoulders" | "clips" | "strap" | "shelf";
};

const LONG_SLEEVES: Seg[] = [[70, 45, 60, 47, 52, 52], [38, 62, 30, 92, 26, 122], [23, 146, 20, 164, 17, 184], [37, 190], [42, 164, 48, 138, 55, 112]];
const longTop = (neck: Seg, hem: Seg[], start: [number, number] = [100, 58]) => whole(start, neck, ...LONG_SLEEVES, ...hem);
const collar = (depth: number): ReactNode => (
  <path className="cloth-2" d={`M80,42C88,50 94,${depth - 6} 100,${depth}C106,${depth - 6} 112,50 120,42L126,50L110,${depth + 8}L100,${depth}L90,${depth + 8}L74,50Z`} />
);
const folds = (...d: string[]) => <g className="fold">{d.map((one) => <path key={one} d={one} />)}</g>;

function trousers(knee: number, hemIn: number, hemOut: number, end: number): string {
  return whole([100, 40], [64, 40], [60, 66, 58, 84, knee, 130], [knee - 2, 160, hemOut, end - 30, hemOut, end], [hemIn, end + 2], [hemIn + 1, end - 50, 95, 128, 98, 100], [100, 98]);
}
const waistband = <><path d="M63,52H137" /><path d="M100,52V96" /><path d="M100,56C109,58 111,72 108,86L100,92" className="stitch" />{both("M66,54C72,66 66,74 61,77")}</>;

const SHAPES: Record<string, (words: string) => Shape> = {
  tshirt: () => ({
    hang: "shoulders",
    body: whole([100, 60], [88, 60, 80, 53, 78, 43], [68, 46, 60, 48, 52, 52], [38, 62, 26, 80, 18, 98], [42, 112], [47, 104, 51, 98, 55, 94], [57, 130, 56, 172, 55, 208], [70, 211, 86, 212, 100, 212]),
    behind: <path className="inside" d="M78,43C88,47 112,47 122,43C121,54 112,60 100,60C88,60 79,54 78,43Z" />,
    lines: <>{both("M75,45C78,58 88,65 100,65")}{both("M55,94C54,82 55,68 58,54")}<path className="stitch" d="M56,204C80,208 120,208 144,204" />{both("M21,94L44,107")}</>,
    over: folds("M66,120C74,140 72,168 68,190", "M132,104C126,130 130,164 134,186", "M100,150C98,168 101,184 99,198"),
  }),
  vest: (w) => {
    const end = w.includes("cropped") ? 168 : 206;
    return {
      hang: "shoulders",
      body: whole([100, 82], [86, 82, 78, 68, 77, 44], [66, 44], [66, 70, 64, 84, 50, 100], [54, 126, 54, end - 40, 53, end], [70, end + 3, 86, end + 4, 100, end + 4]),
      lines: <>{both("M81,44C82,66 89,77 100,77")}{both("M62,45C62,70 60,80 49,95")}<path className="stitch" d={`M54,${end - 5}C80,${end - 1} 120,${end - 1} 146,${end - 5}`} /></>,
      over: folds(`M70,112C76,130 74,${end - 30} 70,${end - 14}`, `M130,106C126,130 128,${end - 34} 132,${end - 16}`),
    };
  },
  shirt: () => ({
    hang: "shoulders",
    body: longTop([92, 56, 84, 50, 80, 42], [[56, 140, 55, 172, 54, 196], [66, 210, 84, 214, 100, 208]], [100, 62]),
    behind: <path className="inside" d="M80,42C90,38 110,38 120,42L110,56H90Z" />,
    over: <>{folds("M68,110C74,136 72,166 68,192", "M134,100C128,130 130,160 134,188")}{collar(62)}</>,
    lines: <><path d="M94,70V210M106,70V210" className="stitch" />{buttons(100, [78, 102, 126, 150, 174, 196])}{both("M55,112C53,92 54,70 58,52")}{both("M19,172L39,177")}<path d="M114,92H136V112L125,118L114,112Z" /></>,
  }),
  polo: () => ({ ...SHAPES.tshirt(""), over: collar(62), lines: <>{buttons(100, [74, 86])}{both("M55,94C54,82 55,68 58,54")}<path d="M94,64V96H106V64" /></> }),
  blouse: (w) => ({
    hang: "shoulders",
    body: whole([100, 60], [90, 60, 82, 52, 80, 42], [68, 44, 58, 46, 50, 54], [26, 62, 14, 100, 16, 130], [16, 152, 22, 164, 26, 172], [42, 174], [50, 158, 56, 132, 56, 108], [58, 136, 52, 172, 48, 198], [66, 206, 84, 208, 100, 208]),
    behind: <path className="inside" d="M80,42C90,46 110,46 120,42C119,53 110,60 100,60C90,60 81,53 80,42Z" />,
    lines: <>{both("M56,108C54,90 53,74 57,56")}{both("M27,164L43,166")}{both("M50,56C46,60 44,66 44,74M46,58C40,64 38,72 38,80")}</>,
    over: <>{folds("M70,96C72,130 66,168 60,194", "M84,90C86,130 82,170 78,198", "M130,96C128,130 134,168 140,194", "M114,88C113,130 118,170 122,198")}
      {/tie|bow/.test(w) && <g className="cloth-2"><path d="M100,64C86,54 76,60 78,72C80,80 92,76 100,68C108,76 120,80 122,72C124,60 114,54 100,64Z" /><path d="M96,70C92,92 86,108 84,122L94,120C98,104 100,88 100,72C101,90 106,108 112,126L121,120C112,104 106,88 104,70Z" /></g>}</>,
  }),
  sweater: (w) => ({
    hang: "shoulders", knit: true,
    body: whole([100, 58], [88, 58, 80, 52, 77, 43], [66, 45, 56, 48, 48, 54], [32, 66, 24, 96, 20, 126], [17, 150, 15, 168, 13, 188], [36, 194], [40, 168, 46, 142, 53, 118], [54, 146, 53, 176, 52, 200], [70, 204, 86, 204, 100, 204]),
    behind: <path className="inside" d="M77,43C88,40 112,40 123,43C120,54 112,58 100,58C88,58 80,54 77,43Z" />,
    lines: <><path d="M53,186C80,190 120,190 147,186" /><path className="stitch" d={ribs(56, 146, 188, 203)} />{both("M15,176L38,181")}{both(ribs(16, 36, 180, 191, 5))}{both("M53,118C50,98 50,78 55,52")}</>,
    over: <>{folds("M68,120C73,140 71,164 67,182", "M134,112C128,134 130,160 134,180")}
      {w.includes("roll") ? <g className="cloth-2"><path d="M78,26C90,22 110,22 122,26L126,54C112,64 88,64 74,54Z" /><path className="stitch" d={ribs(80, 122, 28, 58)} /></g>
        : <path className="band" d="M80,45C84,56 91,61 100,61C109,61 116,56 120,45" />}</>,
  }),
  cardigan: (w) => {
    const end = w.includes("cropped") ? 178 : w.includes("long") ? 222 : 204;
    return {
      hang: "shoulders", knit: true,
      body: longTop([90, 100, 82, 66, 78, 43], [[55, 146, 54, end - 28, 52, end], [70, end + 3, 86, end + 3, 100, end + 3]], [100, 118]),
      behind: <path className="inside" d="M78,43C88,47 112,47 122,43C119,72 110,98 100,118C90,98 81,72 78,43Z" />,
      lines: <>{both("M72,46C76,74 84,100 94,122")}<path d={`M94,122V${end + 2}M106,122V${end + 2}`} />{buttons(100, [130, 150, 170, 190, 210].filter((y) => y < end - 4), 2.8)}
        <path d={`M53,${end - 13}C70,${end - 10} 82,${end - 10} 94,${end - 10}M106,${end - 10}C118,${end - 10} 130,${end - 10} 147,${end - 13}`} />{both("M18,174L39,179")}{both("M55,112C53,92 54,70 58,52")}
        {both(`M62,${end - 46}H86V${end - 22}H62`)}</>,
      over: folds("M68,96C70,112 70,126 68,140", "M133,96C130,112 131,126 133,140"),
    };
  },
  hoodie: (w) => ({
    hang: "shoulders",
    body: whole([100, 64], [88, 64, 78, 58, 74, 46], [64, 47, 54, 50, 47, 56], [31, 68, 24, 98, 20, 128], [17, 152, 15, 168, 13, 188], [36, 194], [40, 168, 46, 142, 53, 118], [54, 146, 53, 176, 52, 202], [70, 206, 86, 206, 100, 206]),
    behind: <><path className="cloth-2" d="M100,14C74,14 64,34 68,54C78,68 122,68 132,54C136,34 126,14 100,14Z" /><path className="inside" d="M100,24C84,24 78,38 80,54C90,64 110,64 120,54C122,38 116,24 100,24Z" /></>,
    lines: <><path d="M53,190C80,194 120,194 147,190" /><path className="stitch" d={ribs(56, 146, 192, 205)} />{both("M15,178L38,183")}{both("M53,118C50,98 50,78 55,53")}
      <path d="M72,150H128L140,180H60Z" />{w.includes("zip") && <path className="zip" d="M100,64V204" />}</>,
    over: <>{folds("M68,104C72,118 72,134 69,146", "M134,102C129,118 130,132 133,146")}<path className="cord" d="M90,62C89,76 88,88 89,102M110,62C111,76 112,90 110,106" /></>,
  }),
  blazer: (w) => {
    const double = w.includes("double");
    return {
      hang: "shoulders",
      body: longTop([92, 102, 84, 70, 80, 42], [[56, 146, 52, 178, 50, 206], [66, 212, 82, 214, 100, 206]], [100, 128]),
      behind: <path className="inside" d="M80,42C90,38 110,38 120,42C118,72 110,104 100,128C90,104 82,72 80,42Z" />,
      over: <>{folds("M64,120C68,146 65,176 60,200", "M138,112C133,140 136,172 140,198")}
        <g className="cloth-2"><path d="M80,42L70,50L66,82L78,84L74,92L100,132C92,102 84,70 80,42Z" /><path d="M120,42L130,50L134,82L122,84L126,92L100,132C108,102 116,70 120,42Z" /></g></>,
      lines: <><path d="M100,130C100,160 98,190 96,208" />{buttons(double ? 90 : 101, [142, 164], 3)}{double && buttons(112, [142, 164], 3)}{both("M56,166H82M56,166V174H82V166")}<path d="M116,108L132,105" />{both("M55,112C53,92 54,70 58,52")}{both("M20,170L40,175")}</>,
    };
  },
  waistcoat: () => ({
    hang: "shoulders",
    body: whole([100, 116], [90, 96, 82, 68, 79, 42], [64, 46], [64, 74, 62, 88, 52, 102], [55, 130, 54, 156, 52, 180], [66, 186, 78, 192, 86, 204], [100, 184]),
    behind: <path className="inside" d="M79,42C90,38 110,38 121,42C118,68 110,96 100,116C90,96 82,68 79,42Z" />,
    lines: <><path d="M100,116V184" />{buttons(103, [126, 142, 158, 174])}{both("M60,150H82")}</>,
  }),
  coat: (w) => {
    const belted = w.includes("belt"), double = w.includes("double");
    return {
      hang: "shoulders",
      body: longTop([92, 88, 84, 66, 79, 41], [[56, 150, 48, 196, 44, 228], [64, 234, 82, 235, 100, 234]], [100, 108]),
      behind: <path className="inside" d="M79,41C90,37 110,37 121,41C118,66 110,90 100,108C90,90 82,66 79,41Z" />,
      over: <>{folds("M64,136C67,166 62,200 56,226", "M80,150C82,180 79,208 76,230", "M138,130C133,162 138,196 143,224")}
        <g className="cloth-2"><path d="M79,41L66,50L62,80L76,83L73,91L100,112C92,90 84,66 79,41Z" /><path d="M121,41L134,50L138,80L124,83L127,91L100,112C108,90 116,66 121,41Z" /></g>
        {belted && <g className="cloth-2"><path d="M54,132C80,137 120,137 146,132V144C120,149 80,149 54,144Z" /><path d="M94,132H110V149H94Z" /><path d="M108,146L116,182L106,184L102,148Z" /></g>}</>,
      lines: <><path d="M100,110V234" />{buttons(double ? 88 : 106, belted ? [120, 162, 184] : [124, 148, 172], 3)}{double && buttons(112, belted ? [120, 162, 184] : [124, 148, 172], 3)}{both("M56,172L76,176M55,178L75,182")}{both("M55,112C53,92 54,70 58,52")}{both("M20,168L40,173")}</>,
    };
  },
  jacket: (w) => {
    const hood = w.includes("hood"), denim = w.includes("denim"), padded = w.includes("padded");
    return {
      hang: "shoulders",
      body: whole([100, 52], [90, 52, 82, 48, 77, 42], [66, 45, 56, 48, 48, 54], [30, 66, 22, 98, 19, 126], [16, 148, 14, 164, 13, 180], [38, 186], [41, 164, 47, 140, 53, 116], [54, 138, 53, 160, 52, 182], [70, 186, 86, 186, 100, 186]),
      behind: hood ? <><path className="cloth-2" d="M100,12C74,12 64,32 68,52C80,64 120,64 132,52C136,32 126,12 100,12Z" /><path className="inside" d="M100,22C84,22 78,36 80,50C90,60 110,60 120,50C122,36 116,22 100,22Z" /></>
        : <path className="inside" d="M77,42C88,36 112,36 123,42L112,54H88Z" />,
      lines: <><path className={denim ? "" : "zip"} d="M100,54V186" />{denim && buttons(104, [68, 90, 112, 134, 156, 176], 2.6)}
        {padded ? <path d="M54,82C80,88 120,88 146,82M54,106C80,112 120,112 146,106M54,130C80,136 120,136 146,130M53,154C80,160 120,160 147,154" /> : both("M62,136L74,160")}
        {padded && both("M36,72L58,78M27,96L54,102M23,120L50,126M19,144L45,150")}
        {denim && <>{both("M64,84H90V104L77,110L64,104Z")}{both("M56,78H98")}</>}
        <path d="M53,172C80,176 120,176 147,172" /><path className="stitch" d={denim ? "" : ribs(56, 146, 174, 185)} />{both("M15,168L39,173")}{both("M53,116C50,98 50,78 55,52")}</>,
      over: hood ? undefined : <path className="cloth-2" d={denim ? "M77,40C88,46 95,50 100,54L88,68L68,50Z M123,40C112,46 105,50 100,54L112,68L132,50Z" : "M76,34C88,40 112,40 124,34L124,46C114,54 86,54 76,46Z"} />,
    };
  },
  dress: (w) => {
    const slip = w.includes("slip"), wrap = w.includes("wrap"), shirt = w.includes("shirt"), pleat = w.includes("pleat");
    const end = /midi|maxi|long/.test(w) ? 234 : 222;
    const skirt: Seg[] = slip ? [[56, 116, 60, 130, 54, 160], [48, 190, 46, 210, 44, end], [66, end + 4, 84, end + 4, 100, end + 4]]
      : [[60, 104, 64, 112, 66, 118], [54, 150, 40, 190, 32, end - 4], [56, end + 4, 80, end + 6, 100, end + 6]];
    const body = slip ? whole([100, 74], [92, 72, 82, 62, 78, 42], [74, 42], [72, 62, 66, 78, 56, 92], ...skirt)
      : whole([100, wrap ? 92 : 62], wrap ? [92, 84, 82, 62, 78, 42] : [88, 62, 80, 54, 78, 42], [68, 44, 60, 47, 53, 51], [42, 58, 34, 72, 29, 88], [50, 98], [53, 90], ...skirt);
    return {
      hang: "shoulders", body,
      behind: slip ? undefined : <path className="inside" d={wrap ? "M78,42C90,46 110,46 122,42C118,62 108,84 100,92C92,84 82,62 78,42Z" : "M78,42C88,46 112,46 122,42C120,54 112,62 100,62C88,62 80,54 78,42Z"} />,
      lines: <>{!slip && <path d="M66,118C80,122 120,122 134,118" />}{wrap && <><path d="M122,42C116,70 96,98 67,116M133,119C120,150 108,190 104,226" /><path d="M66,118C58,128 54,136 52,148M66,118C62,132 62,142 64,152" /></>}
        {shirt && <><path d="M100,62V226" />{buttons(100, [74, 92, 110, 134, 158, 182], 2.4)}</>}{!slip && both("M53,90C52,78 54,64 58,50")}
        <path className="stitch" d={slip ? `M46,${end - 6}C70,${end - 1} 130,${end - 1} 154,${end - 6}` : `M35,${end - 10}C70,${end - 2} 130,${end - 2} 165,${end - 10}`} /></>,
      over: <>{pleat ? <g className="fold strong"><path d={`M74,122C70,160 60,196 54,${end}M84,122C82,160 76,198 72,${end + 3}M94,122C94,160 92,198 90,${end + 4}M106,122C106,160 108,198 110,${end + 4}M116,122C118,160 124,198 128,${end + 3}M126,122C130,160 140,196 146,${end}`} /></g>
        : folds("M78,130C74,164 64,196 56,218", "M96,134C94,168 90,196 88,222", "M122,130C126,164 138,196 146,216")}{shirt && collar(64)}</>,
    };
  },
  skirt: (w) => {
    const end = w.includes("mini") ? 142 : w.includes("midi") ? 212 : 178;
    const out = w.includes("mini") ? 50 : w.includes("midi") ? 36 : 40;
    return {
      hang: "clips",
      body: whole([100, 40], [68, 40], [64, 66, out + 8, end - 40, out, end], [64, end + 7, 84, end + 8, 100, end + 8]),
      lines: <><path d="M67,51C84,53 116,53 133,51" />{w.includes("wrap") ? <path d={`M126,52C118,90 108,${end - 20} 112,${end + 7}`} /> : <path className="stitch" d={`M${out + 2},${end - 6}C70,${end + 2} 130,${end + 2} ${198 - out},${end - 6}`} />}</>,
      over: w.includes("pleat") ? <g className="fold strong"><path d={[0, 1, 2, 3, 4, 5].map((n) => { const x = 74 + n * 10.4, spread = (x - 100) * 0.95; return `M${x},53C${x + spread * 0.2},90 ${x + spread * 0.7},${end - 30} ${x + spread},${end + 6}`; }).join("")} /></g>
        : folds(`M82,58C78,90 70,${end - 30} 64,${end}`, `M118,58C122,90 132,${end - 30} 138,${end}`, `M100,64C99,100 98,${end - 24} 96,${end}`),
    };
  },
  trousers: (w) => {
    const wide = /wide|flare/.test(w), slim = /slim|skinny/.test(w), end = w.includes("cropped") ? 200 : 228;
    return {
      hang: "clips",
      body: wide ? trousers(48, 94, 36, end) : slim ? trousers(62, 88, 66, end) : trousers(56, 92, 54, end),
      lines: <>{waistband}{both(wide ? `M38,${end - 6}H94` : `M${slim ? 67 : 55},${end - 6}H${slim ? 88 : 92}`)}{["M72,40V52", "M128,40V52"].map((d) => <path key={d} d={d} />)}</>,
      over: folds(`M80,84C78,120 76,170 ${wide ? 66 : 76},${end - 10}`, `M121,84C122,120 124,170 ${wide ? 134 : 124},${end - 10}`),
    };
  },
  leggings: () => ({
    hang: "clips",
    body: trousers(66, 87, 72, 230),
    lines: <><path d="M63,56H137" /><path d="M100,56V98" /></>,
    over: folds("M82,80C80,124 80,170 80,214", "M119,80C121,124 121,170 121,214"),
  }),
  shorts: (w) => ({
    hang: "clips",
    body: whole([100, 40], [64, 40], [58, 70, 50, 104, 44, 138], [62, 144, 80, 145, 94, 143], [95, 128, 97, 112, 100, 104]),
    lines: <>{waistband}{both("M46,131C62,137 80,138 95,136")}{w.includes("cargo") && both("M50,100H72V122H49")}</>,
    over: folds("M80,82C78,102 74,118 70,132", "M121,82C123,102 126,118 130,132"),
  }),
  jumpsuit: (w) => {
    const wide = w.includes("wide");
    return {
      hang: "shoulders",
      body: whole([100, 74], [88, 72, 80, 60, 78, 42], [64, 45], [64, 66, 62, 76, 52, 86], [58, 98, 64, 106, 66, 114], [58, 140, wide ? 50 : 58, 180, wide ? 44 : 62, 230], [92, 232], [94, 196, 97, 168, 100, 152]),
      behind: <path className="inside" d="M78,42C88,46 112,46 122,42C120,60 112,72 100,74C88,72 80,60 78,42Z" />,
      lines: <><path d="M66,114C80,118 120,118 134,114M66,108C80,112 120,112 134,108" /><path d="M100,118V152" />{buttons(100, [84, 98], 2.4)}{both("M70,122C72,132 68,140 62,144")}</>,
      over: folds("M82,124C80,160 76,196 72,220", "M119,124C121,160 125,196 129,220"),
    };
  },
  dungarees: () => ({
    hang: "shoulders",
    body: whole([100, 66], [80, 66], [76, 42], [68, 42], [68, 70, 68, 90, 62, 112], [58, 140, 54, 180, 54, 230], [92, 232], [94, 196, 97, 168, 100, 152]),
    lines: <><path d="M63,112H137" /><path d="M86,78H114V98H86Z" />{buttons(76, [70], 3)}{buttons(124, [70], 3)}<path d="M100,112V152" />{both("M68,118C70,130 66,138 60,142")}</>,
  }),
  swimsuit: (w) => ({
    hang: "shoulders",
    body: whole([100, w.includes("low") ? 96 : 84], [88, 82, 82, 66, 80, 42], [71, 42], [71, 66, 68, 82, 58, 96], [64, 116, 66, 128, 58, 156], [76, 164, 88, 184, 92, 204], [96, 207, 98, 207, 100, 207]),
    lines: <>{both("M61,152C78,160 90,180 95,202")}{w.includes("ruched") && <path d="M66,122C80,128 120,118 134,124M64,134C84,128 116,140 136,132M62,146C84,142 118,150 138,142" />}</>,
    over: folds("M84,104C82,124 82,140 86,158", "M118,100C120,120 119,138 114,156"),
  }),
  bikini: () => ({
    hang: "strap",
    body: "M58,92C62,78 74,72 84,88C90,98 94,104 100,104C106,104 110,98 116,88C126,72 138,78 142,92C144,108 132,116 118,114C110,113 104,110 100,110C96,110 90,113 82,114C68,116 56,108 58,92ZM54,154H146C144,164 142,170 138,174C122,178 112,192 108,206H92C88,192 78,178 62,174C58,170 56,164 54,154Z",
    lines: <path d="M66,80L84,44M134,80L116,44M55,161H145" />,
  }),
  briefs: () => ({
    hang: "clips",
    body: "M50,96H150C148,112 146,122 142,130C124,136 112,152 108,170H92C88,152 76,136 58,130C54,122 52,112 50,96Z",
    lines: <><path d="M50,105H149" /><path d="M59,127C78,133 90,150 95,168M141,127C122,133 110,150 105,168" /></>,
  }),
  bra: () => ({
    hang: "strap",
    body: "M50,126C52,104 62,92 76,92C88,98 94,112 100,118C106,112 112,98 124,92C138,92 148,104 150,126C146,146 118,150 100,132C82,150 54,146 50,126Z",
    lines: <><path d="M70,94L76,44M130,94L124,44" /><path d="M58,134C70,142 86,138 98,126M142,134C130,142 114,138 102,126" /></>,
  }),
  socks: () => ({
    hang: "clips",
    body: "M62,44H94V138C94,148 88,154 78,162L58,180C46,190 28,180 34,166L58,142C61,139 62,136 62,130ZM112,44H144V138C144,148 138,154 128,162L108,180C96,190 78,180 84,166L108,142C111,139 112,136 112,130Z",
    lines: <><path d="M62,60H94M112,60H144" /><path className="stitch" d={ribs(62, 94, 46, 59) + ribs(112, 144, 46, 59)} /><path d="M38,164C44,166 50,174 50,184M88,164C94,166 100,174 100,184M80,160C84,154 90,150 94,148M130,160C134,154 140,150 144,148" /></>,
  }),
  sneakers: (w) => {
    const chunky = w.includes("chunky"), slip = w.includes("slip");
    return {
      hang: "shelf",
      behind: <path className="sole" d={chunky ? "M16,168C14,190 20,200 34,202H168C182,202 188,190 184,170Z" : "M18,176C16,192 22,200 34,200H168C180,200 186,192 184,176Z"} />,
      body: "M18,176C16,158 26,148 48,142C70,136 88,124 102,104C106,98 112,98 118,102C128,109 142,110 154,102C160,98 168,100 170,108C174,126 182,150 184,176Z",
      lines: <><path d="M18,170C70,176 130,176 184,170" /><path d="M20,166C28,152 44,150 58,160C62,164 64,168 64,173" />{slip ? <path d="M108,100C108,122 128,132 150,124C160,120 168,114 170,108" />
        : <><path d="M66,136C78,146 90,160 96,174M104,102C112,120 122,140 124,174" /><path className="lace" d="M74,132L88,142M82,126L97,136M90,119L105,129M97,111L112,121" /></>}<path d="M156,102C158,124 160,150 160,172" /></>,
    };
  },
  boots: (w) => {
    const tall = !/ankle|chelsea/.test(w), top = tall ? 58 : 92;
    return {
      hang: "shelf",
      behind: <path className="sole" d="M24,190C22,200 26,204 34,204H112L118,196H138V204H172V188Z" />,
      body: `M24,192C22,174 32,164 56,158C82,152 96,142 100,122V${top}C120,${top - 6} 146,${top - 6} 168,${top}C166,120 168,160 172,192Z`,
      lines: <>{w.includes("chelsea") ? <path d={`M118,${top}C120,120 124,136 134,146C144,136 148,120 150,${top}`} /> : <path d={`M101,${top + 10}C122,${top + 5} 146,${top + 5} 167,${top + 10}`} />}<path d="M24,186C70,190 130,190 171,186" />
        {w.includes("lace") && <path className="lace" d={`M84,150L102,158M92,142L110,150M98,130L116,137M100,116L118,121M100,102L118,106`} />}<path d="M150,150C158,156 164,168 170,184" /></>,
      over: folds("M112,132C122,142 134,144 146,140", "M106,146C116,156 128,158 140,154"),
    };
  },
  sandals: (w) => {
    const heel = /heel|wedge/.test(w);
    return {
      hang: "shelf",
      behind: heel ? <><path className="sole" d="M18,190C44,192 78,184 112,164C132,152 156,146 176,148L178,158C156,158 138,166 118,178C84,198 46,206 20,202Z" /><path className="sole" d="M150,154H178L174,204H154Z" /></>
        : <path className="sole" d="M18,186C60,192 130,190 180,184C186,196 180,202 168,202H32C20,202 14,196 18,186Z" />,
      body: heel ? "M40,190C38,168 52,152 74,150C84,160 90,170 92,178C76,186 58,190 40,190ZM146,150C142,128 144,108 150,94L174,96C178,116 178,134 176,150Z"
        : "M44,188C42,162 58,144 82,142C96,152 104,170 106,188ZM146,187C142,160 144,136 150,118L176,120C180,144 182,166 180,185Z",
      lines: heel ? <><path d="M56,188C56,172 66,158 80,156M92,176C108,150 126,118 148,104M150,112L176,114" /><circle cx="162" cy="113" r="4" className="button" /></>
        : <><path d="M62,188C60,170 70,154 86,150M104,176C116,150 130,134 146,130M147,134L178,136" /><circle cx="163" cy="135" r="4" className="button" /></>,
    };
  },
  shoe: () => ({
    hang: "shelf",
    behind: <path className="sole" d="M18,188C16,198 22,202 32,202H168C178,202 184,196 182,184Z" />,
    body: "M18,190C18,172 36,164 62,158C78,154 90,148 98,140C104,158 132,160 146,132C158,124 172,128 176,138C180,154 182,172 182,188Z",
    lines: <path d="M98,140C96,158 82,168 64,166M20,184C70,188 130,188 181,182" />,
  }),
  bag: (w) => w.includes("backpack") ? {
    hang: "strap",
    behind: <path className="strap" d="M84,66C84,40 116,40 116,66" />,
    body: "M52,98C52,70 70,60 100,60C130,60 148,70 148,98V204C148,214 142,218 132,218H68C58,218 52,214 52,204Z",
    lines: <><path d="M52,106C80,120 120,120 148,106" /><path d="M66,146H134V200H66Z" /><path d="M66,160H134" />{buttons(100, [118], 4)}</>,
  } : w.includes("crossbody") ? {
    hang: "strap",
    behind: <path className="strap" d="M50,128C52,70 82,38 100,38C118,38 148,70 150,128" />,
    body: "M42,128H158C162,128 164,131 164,135V194C164,204 158,208 148,208H52C42,208 36,204 36,194V135C36,131 38,128 42,128Z",
    lines: <><path d="M36,132C44,168 74,174 100,174C126,174 156,168 164,132" />{buttons(100, [166], 5)}</>,
  } : {
    hang: "strap",
    behind: <path className="strap" d="M72,104C72,56 82,40 100,40C118,40 128,56 128,104" />,
    body: "M46,96H154L168,208C168,214 164,217 158,217H42C36,217 32,214 32,208Z",
    lines: <><path d="M45,106H155" />{both("M68,96V120H76V96")}<path className="stitch" d="M36,206H164" /></>,
    over: folds("M66,140C64,160 60,184 58,198", "M136,134C138,160 142,182 144,198"),
  },
  scarf: () => ({
    hang: "shoulders", knit: true,
    body: "M66,50C80,42 120,42 134,50C140,58 138,68 128,74C132,110 132,160 134,204H98C98,170 97,140 96,112C94,140 92,168 90,190H56C58,150 62,108 72,74C62,68 60,58 66,50Z",
    lines: <><path d="M72,74C88,84 112,84 128,74M96,112C95,100 94,92 92,82" /><path className="fringe" d={ribs(57, 91, 190, 206, 5) + ribs(98, 134, 204, 220, 5)} /></>,
    over: folds("M84,92C80,124 76,156 74,180", "M116,90C116,130 116,164 117,194"),
  }),
  hat: (w) => /brim|straw|wide|felt|cap/.test(w) ? {
    hang: "shelf",
    behind: <path className="cloth-2" d="M8,180C24,164 176,164 192,180C196,196 150,204 100,204C50,204 4,196 8,180Z" />,
    body: "M54,178C52,140 62,112 82,108C92,106 96,114 100,114C104,114 108,106 118,108C138,112 148,140 146,178C130,186 70,186 54,178Z",
    lines: <><path className="ribbon" d="M54,170C76,179 124,179 146,170" /><path d="M100,114C98,124 98,132 100,140" /></>,
  } : {
    hang: "shelf", knit: true,
    body: "M46,166C42,118 66,88 100,88C134,88 158,118 154,166Z",
    behind: <circle cx="100" cy="82" r="13" className="cloth-2" />,
    over: <g className="cloth-2"><path d="M40,162C38,158 40,154 44,154H156C160,154 162,158 160,162L158,196C158,201 155,204 150,204H50C45,204 42,201 42,196Z" /><path className="stitch" d={ribs(48, 156, 156, 202, 7)} /></g>,
    lines: <path className="stitch" d="M72,154C70,126 78,104 92,90M100,154V89M128,154C130,126 122,104 108,90" />,
  },
};

// The first match wins, so the more exact words come first.
const KINDS: [RegExp, string][] = [
  [/t-shirt/, "tshirt"], [/polo/, "polo"], [/vest top|tank|camisole|underwear top/, "vest"], [/dungaree|overall/, "dungarees"], [/jumpsuit|playsuit|sleep ?bag|sleeping/, "jumpsuit"],
  [/dress|night gown|sarong/, "dress"], [/skirt/, "skirt"], [/blouse|^top$/, "blouse"], [/blazer/, "blazer"], [/waistcoat/, "waistcoat"], [/shirt|pyjama set/, "shirt"],
  [/swimwear bottom|underwear bottom|briefs/, "briefs"], [/bikini|swimwear/, "bikini"], [/swimsuit|bodysuit|underwear body/, "swimsuit"], [/^bra/, "bra"],
  [/leggings|tights|long john/, "leggings"], [/shorts/, "shorts"], [/trousers|pyjama bottom|jeans/, "trousers"], [/cardigan/, "cardigan"], [/hoodie/, "hoodie"], [/sweater|jumper/, "sweater"],
  [/coat|robe/, "coat"], [/jacket/, "jacket"], [/sock/, "socks"], [/sneaker/, "sneakers"], [/boot/, "boots"], [/sandal|flip flop|wedge/, "sandals"],
  [/shoe|slipper|ballerina|heels|pumps|moccasin/, "shoe"], [/bag|wallet/, "bag"], [/scarf|tie|glove/, "scarf"], [/hat|beanie|cap/, "hat"],
];
// The middle of the smaller drawings, so that they sit in the middle of a tile when they are not on the rail.
const MIDDLE: Record<string, number> = { shorts: 93, sneakers: 152, shoe: 150, sandals: 150, boots: 132, hat: 146, bikini: 126, bra: 108, briefs: 133, socks: 114, sweater: 116, tshirt: 126 };
const kindOf = (type: string) => KINDS.find(([words]) => words.test(type.toLowerCase()))?.[1];

export type Look = { name: string; type: string; colour: string; pattern: string };

/** The drawing on a quiet background, as every list shows it. */
export const Tile = ({ look, small }: { look: Look; small?: boolean }) => (
  <span className={small ? "tile tile-small" : "tile"}><Garment look={look} /></span>
);

export function Garment({ look, hung }: { look: Look; hung?: boolean }) {
  const id = useId();
  const kind = kindOf(look.type);
  const base = cloth(look.colour), pale = light(base) > 0.6;
  const words = `${look.name} ${look.type}`.toLowerCase();
  const shape: Shape = kind ? SHAPES[kind](words) : {
    // Something this shop has no drawing for: a folded piece of its cloth.
    hang: "shelf", body: "M34,120C34,112 38,108 46,108H154C162,108 166,112 166,120V192C166,200 162,204 154,204H46C38,204 34,200 34,192Z",
    lines: <path d="M34,140H166M34,172H166" />,
  };
  const ink = css(mix(base, pale ? [70, 62, 74] : [8, 8, 16], pale ? 0.62 : 0.55));
  const weave = weaveOf(look.pattern);
  const mark = pale ? css(mix(base, [40, 44, 72], 0.55)) : css(mix(base, [255, 255, 255], 0.72));
  const flat = ["bag", "sneakers", "boots", "sandals", "shoe"].includes(kind ?? "");

  return (
    <svg className={`garment${hung ? " hung" : ""}`} viewBox={hung ? "0 -34 200 280" : `0 ${(words.includes("mini") && kind === "skirt" ? 92 : MIDDLE[kind ?? ""] ?? 126) - 123} 200 246`} aria-hidden="true"
         style={{ "--cloth": css(base), "--cloth-2": css(mix(base, pale ? [90, 84, 98] : [0, 0, 0], pale ? 0.1 : 0.14)), "--inside": css(mix(base, [18, 16, 26], pale ? 0.34 : 0.5)), "--seam": ink } as CSSProperties}>
      <defs>
        <clipPath id={`${id}c`}><path d={shape.body} /></clipPath>
        <linearGradient id={`${id}s`} x1="0" x2="1" y1="0" y2="0.25">
          <stop offset="0" stopColor="#fff" stopOpacity={pale ? 0.35 : 0.16} /><stop offset="0.42" stopColor="#fff" stopOpacity="0" />
          <stop offset="1" stopColor="#120c1e" stopOpacity={pale ? 0.13 : 0.26} />
        </linearGradient>
        {weave === "stripe" && <pattern id={`${id}w`} width="12" height={flat ? 12 : 13} patternUnits="userSpaceOnUse"><rect width="12" height="4.5" fill={mark} /></pattern>}
        {weave === "check" && <pattern id={`${id}w`} width="24" height="24" patternUnits="userSpaceOnUse"><rect width="12" height="24" fill={mark} opacity=".42" /><rect width="24" height="12" fill={mark} opacity=".42" /><path d="M18,0V24M0,18H24" stroke={mark} strokeWidth="1" opacity=".6" /></pattern>}
        {weave === "dot" && <pattern id={`${id}w`} width="16" height="16" patternUnits="userSpaceOnUse"><circle cx="4" cy="4" r="2.5" fill={mark} /><circle cx="12" cy="12" r="2.5" fill={mark} /></pattern>}
        {weave === "print" && <pattern id={`${id}w`} width="38" height="40" patternUnits="userSpaceOnUse"><g fill={mark}>
          {[0, 72, 144, 216, 288].map((turn) => <ellipse key={turn} cx="11" cy="7" rx="2.7" ry="4.6" transform={`rotate(${turn} 11 12)`} />)}
          {[30, 102, 174, 246, 318].map((turn) => <ellipse key={turn} cx="29" cy="28.6" rx="1.9" ry="3.3" transform={`rotate(${turn} 29 32)`} />)}
          <path d="M25,9C29,6 33,7 35,11C31,13 27,13 25,9ZM6,31C9,27 13,28 15,31C12,34 8,34 6,31Z" opacity=".7" /></g><circle cx="11" cy="12" r="1.9" fill="var(--cloth)" /></pattern>}
        {shape.knit && <pattern id={`${id}k`} width="6" height="5" patternUnits="userSpaceOnUse"><path d="M0,0L3,3L6,0" fill="none" stroke="var(--seam)" strokeWidth=".7" opacity=".38" /></pattern>}
      </defs>
      {hung && shape.hang !== "shelf" && (
        <g className="hanger">
          <path d="M100,30V8C100,2 108,0 108,-8C108,-15 102,-20 96,-20C90,-20 86,-16 86,-10" />
          {shape.hang === "shoulders" && <path className="wood" d="M100,28C84,32 66,42 54,54C70,48 86,44 100,44C114,44 130,48 146,54C134,42 116,32 100,28Z" />}
          {shape.hang === "clips" && <><path className="wood" d="M58,28H142V34H58Z" /><path className="clip" d="M68,30V48M132,30V48" /></>}
          {shape.hang === "strap" && <path d="M92,38C92,46 108,46 108,38" />}
        </g>
      )}
      {hung && shape.hang === "shelf" && (
        <g className="hanger"><path className="cable" d="M14,-22V206M186,-22V206" /><path className="wood" d="M4,204H196V212H4Z" /></g>
      )}
      <g className="behind">{shape.behind}</g>
      <path className="body" d={shape.body} />
      <g clipPath={`url(#${id}c)`}>
        {weave !== "plain" && <rect y="-34" width="200" height="290" fill={`url(#${id}w)`} />}
        {shape.knit && <rect y="-34" width="200" height="290" fill={`url(#${id}k)`} />}
        <rect y="-34" width="200" height="290" fill={`url(#${id}s)`} />
      </g>
      <path className="outline" d={shape.body} />
      <g className="lines">{shape.lines}</g>
      <g className="over">{shape.over}</g>
    </svg>
  );
}
