export type Role = "shopper" | "merchandiser" | "analyst" | "admin";
export type User = { user_id: number; email: string; role: Role; personalise: boolean };

export type Article = {
  article_id: number;
  name: string;
  type: string;
  colour: string;
  pattern: string;
  price: number;
  price_band: 1 | 2 | 3 | null;
  in_stock: boolean;
  only_left: number | null;
};
export type ArticleDetails = Article & {
  description: string;
  department: string;
  section: string;
  other_colours: { article_id: number; colour: string; in_stock: boolean }[];
};
export type ArticlePage = { articles: Article[]; page: number; has_more: boolean };
export type Picks = { request_id: number | null; personal: boolean; articles: Pick[] };
export type Site = { demo_accounts: boolean; invented: boolean; online_model: boolean };
export type RateNext = {
  stage: "tuning" | "test" | null;
  total: number;
  done: number;
  request: { id: string; text: string; articles: (Article & { description: string; section: string })[] } | null;
};
export type Pick = Article & { reason: string };
export type Said =
  | { sender: "shopper"; text: string }
  | { sender: "assistant"; text: string; is_question: boolean; request_id: number | null; articles: Pick[] };
export type ChatReply = { conversation_id: number; reply: Extract<Said, { sender: "assistant" }> };
export type Choice = { id: number; name: string };
export type FilterChoices = { types: Choice[]; colours: Choice[]; sections: string[] };

export type CartItem = Article & { quantity: number; available: boolean };
export type Cart = { items: CartItem[]; total: number; can_order: boolean };
export type Order = {
  order_id: number;
  status: string;
  placed_at: string;
  total: number;
  items: { article_id: number; name: string; colour: string; quantity: number; price: number }[];
};
export type StockDetails = {
  article_id: number;
  price: number;
  stock: number;
  price_history: { valid_from: string; price: number }[];
};
export type Account = { user_id: number; email: string; role: Role; created_at: string };

export type Score = {
  test_set: string;
  model: string;
  metric: string;
  customer_group: string;
  value: number;
  low: number;
  high: number;
  customers: number;
  run_at: string;
};

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export async function api<T>(path: string, method = "GET", body?: unknown, signal?: AbortSignal): Promise<T> {
  let reply: Response;
  try {
    reply = await fetch(`/api${path}`, {
      method,
      signal,
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch (error) {
    if (signal?.aborted) throw error;
    throw new ApiError(0, "The shop cannot be reached. Check that the server is running.");
  }
  if (reply.status === 204) return undefined as T;
  const data = await reply.json().catch(() => null);
  if (!reply.ok) {
    const detail = data?.detail;
    throw new ApiError(reply.status, typeof detail === "string" ? detail : "That did not work. Check what you entered.");
  }
  return data as T;
}

export const message = (error: unknown) => (error instanceof Error ? error.message : "Something went wrong.");

// H&M disguises its prices, so they are shown as points and never as money.
export const points = (price: number) =>
  `${(price * 1000).toLocaleString("en", { minimumFractionDigits: 1, maximumFractionDigits: 1 })} pts`;
export const BANDS = { 1: "Lower price", 2: "Middle price", 3: "Higher price" } as const;
export const day = (iso: string) =>
  new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" });
