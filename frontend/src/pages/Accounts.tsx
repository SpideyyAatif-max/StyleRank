import { useState, type FormEvent } from "react";
import { api, day, message, type Account, type Role } from "../api";
import { useSession } from "../session";
import { useLoad } from "../useLoad";

const ROLES: Role[] = ["shopper", "merchandiser", "analyst", "admin"];

export function Accounts() {
  const { user } = useSession();
  const [words, setWords] = useState("");
  const [query, setQuery] = useState("");
  const [note, setNote] = useState("");
  const { data, error, replace } = useLoad<Account[]>(`/staff/users?q=${encodeURIComponent(query)}`);

  async function change(account: Account, role: Role) {
    try {
      await api(`/staff/users/${account.user_id}`, "PATCH", { role });
      replace(data!.map((a) => (a.user_id === account.user_id ? { ...a, role } : a)));
      setNote(`${account.email} is now ${role === "admin" || role === "analyst" ? "an" : "a"} ${role}.`);
    } catch (reason) {
      setNote(message(reason));
    }
  }
  return (
    <>
      <h1>Accounts</h1>
      <form className="search" role="search" onSubmit={(e: FormEvent) => { e.preventDefault(); setQuery(words.trim()); }}>
        <input type="search" aria-label="Search by email" placeholder="Part of an email address" value={words}
               onChange={(e) => setWords(e.target.value)} />
        <button>Search</button>
      </form>
      <p role="status">{note}</p>
      {error && <p className="notice" role="alert">{error}</p>}
      {data && !data.length && <p className="notice">No account matches.</p>}
      {data && data.length > 0 && (
        <div className="scroll">
          <table>
            <thead><tr><th>Email</th><th>Joined</th><th>Role</th></tr></thead>
            <tbody>
              {data.map((account) => (
                <tr key={account.user_id}>
                  <td>{account.email}</td>
                  <td>{day(account.created_at)}</td>
                  <td>
                    <select value={account.role} aria-label={`Role of ${account.email}`} disabled={account.user_id === user?.user_id}
                            onChange={(e) => change(account, e.target.value as Role)}>
                      {ROLES.map((role) => <option key={role}>{role}</option>)}
                    </select>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="hint">Up to 50 accounts, staff first.</p>
        </div>
      )}
    </>
  );
}
