import React, { useState, useEffect, useCallback } from "https://esm.sh/react@18.3.1";
import { createRoot } from "https://esm.sh/react-dom@18.3.1/client";
import htm from "https://esm.sh/htm@3.1.1";

const html = htm.bind(React.createElement);

const STATUSES = ["open", "in_progress", "resolved", "closed"];
const PRIORITIES = ["low", "medium", "high", "urgent"];
const CATEGORIES = ["billing", "technical", "account", "shipping", "general"];
const PAGE_SIZE = 10;

const label = (s) => s.replace("_", " ").replace(/^\w/, (c) => c.toUpperCase());
// SQLite returns UTC timestamps without a zone suffix, so add one.
const when = (s) => new Date(/Z|[+-]\d\d:\d\d$/.test(s) ? s : s + "Z").toLocaleString([], { dateStyle: "medium", timeStyle: "short" });

async function api(path, { method = "GET", body, form, file, blob } = {}) {
  const headers = {};
  const token = localStorage.getItem("token");
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body) headers["Content-Type"] = "application/json";
  const res = await fetch(path, { method, headers, body: file || (form ? new URLSearchParams(form) : body && JSON.stringify(body)) });
  if (res.status === 401 && token) window.dispatchEvent(new Event("logout"));
  if (blob && res.ok) return res.blob();
  const data = res.status === 204 ? null : await res.json().catch(() => null);
  if (!res.ok) {
    const d = data?.detail;
    throw new Error(Array.isArray(d) ? d.map((e) => `${e.loc.at(-1)}: ${e.msg}`).join("; ") : d || res.statusText);
  }
  return data;
}

const Badge = ({ value }) => html`<span class=${`badge ${value}`}>${label(value)}</span>`;

const Select = ({ value, options, onChange, all, name }) => html`
  <select value=${value} onChange=${(e) => onChange(e.target.value)} aria-label=${all || name}>
    ${all && html`<option value="">${all}</option>`}
    ${options.map((o) => html`<option key=${o} value=${o}>${label(o)}</option>`)}
  </select>`;

const Modal = ({ title, onClose, children, side }) => html`
  <div class=${`overlay ${side ? "side" : ""}`} onMouseDown=${(e) => e.target === e.currentTarget && onClose()}>
    <div class="modal" role="dialog" aria-label=${title}>
      <header><h2>${title}</h2><button class="ghost" onClick=${onClose} aria-label="Close">✕</button></header>
      ${children}
    </div>
  </div>`;

function Auth({ onLogin }) {
  const [register, setRegister] = useState(false);
  const [f, setF] = useState({ full_name: "", email: "", password: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const bind = (k) => ({ value: f[k], onChange: (e) => setF({ ...f, [k]: e.target.value }), required: true });

  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      if (register) await api("/auth/register", { method: "POST", body: f });
      const t = await api("/auth/login", { method: "POST", form: { username: f.email, password: f.password } });
      localStorage.setItem("token", t.access_token);
      await onLogin();
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  }

  return html`
    <main class="auth">
      <section class="hero">
        <h1>HelpDesk</h1>
        <p>Raise tickets, let AI triage them, and resolve them faster.</p>
      </section>
      <form class="card" onSubmit=${submit}>
        <h2>${register ? "Create account" : "Sign in"}</h2>
        ${register && html`<label>Full name<input minLength="2" ...${bind("full_name")} /></label>`}
        <label>Email<input type="email" ...${bind("email")} /></label>
        <label>Password<input type="password" minLength=${register ? 8 : 1} ...${bind("password")} /></label>
        ${error && html`<p class="error">${error}</p>`}
        <button disabled=${busy}>${busy ? "Please wait…" : register ? "Register" : "Sign in"}</button>
        <button type="button" class="link" onClick=${() => { setRegister(!register); setError(""); }}>
          ${register ? "Have an account? Sign in" : "New here? Create an account"}
        </button>
      </form>
    </main>`;
}

function NewTicket({ onClose, onCreated }) {
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    try {
      onCreated(await api("/tickets", { method: "POST", body: { title, description } }));
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  }

  return html`
    <${Modal} title="New ticket" onClose=${onClose}>
      <form onSubmit=${submit}>
        <label>Title<input value=${title} onChange=${(e) => setTitle(e.target.value)} minLength="5" maxLength="200" required autoFocus /></label>
        <label>Description<textarea rows="6" value=${description} onChange=${(e) => setDescription(e.target.value)} minLength="10" maxLength="5000" required /></label>
        ${error && html`<p class="error">${error}</p>`}
        <button disabled=${busy}>${busy ? "Creating…" : "Create ticket"}</button>
      </form>
    <//>`;
}

function TicketDetail({ id, user, users, onClose, onChanged }) {
  const staff = user.role !== "customer";
  const [ticket, setTicket] = useState(null);
  const [comments, setComments] = useState([]);
  const [history, setHistory] = useState([]);
  const [files, setFiles] = useState([]);
  const [body, setBody] = useState("");
  const [internal, setInternal] = useState(false);
  const [summary, setSummary] = useState("");
  const [similar, setSimilar] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");

  const load = useCallback(async () => {
    const [t, c, h, f] = await Promise.all([api(`/tickets/${id}`), api(`/tickets/${id}/comments`), api(`/tickets/${id}/history`), api(`/tickets/${id}/attachments`)]);
    setTicket(t);
    setComments(c);
    setHistory(h);
    setFiles(f);
  }, [id]);

  useEffect(() => { load().catch((e) => setError(e.message)); }, [load]);

  async function run(name, fn) {
    setBusy(name);
    setError("");
    try { await fn(); } catch (e) { setError(e.message); }
    setBusy("");
  }

  const upload = (e) => {
    const input = e.target;
    const picked = input.files[0];
    if (!picked) return;
    const form = new FormData();
    form.append("file", picked);
    run("upload", async () => {
      await api(`/tickets/${id}/attachments`, { method: "POST", file: form });
      await load();
    }).then(() => { input.value = ""; });
  };

  const download = (f) => run("download", async () => {
    const url = URL.createObjectURL(await api(`/tickets/${id}/attachments/${f.id}`, { blob: true }));
    Object.assign(document.createElement("a"), { href: url, download: f.filename }).click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  });

  const change = (path, payload) => run("save", async () => {
    await api(path, { method: "PATCH", body: payload });
    onChanged();
    await load();
  });

  const author = (uid) => uid === user.id ? "You" : users.find((u) => u.id === uid)?.full_name || (ticket && uid === ticket.customer_id ? "Customer" : `User #${uid}`);

  if (!ticket) return html`<${Modal} title=${`Ticket #${id}`} onClose=${onClose} side><p class=${error ? "error" : "muted"}>${error || "Loading…"}</p><//>`;

  return html`
    <${Modal} title=${`#${ticket.id} · ${ticket.title}`} onClose=${onClose} side>
      <div class="chips">
        <${Badge} value=${ticket.status} /><${Badge} value=${ticket.priority} /><${Badge} value=${ticket.category} /><${Badge} value=${ticket.sentiment} />
        ${ticket.ai_triaged && html`<span class="badge ai"></span>`}
      </div>
      <p class="muted">Opened ${when(ticket.created_at)}</p>
      <p class="description">${ticket.description}</p>
      ${error && html`<p class="error">${error}</p>`}

      ${staff && html`
        <div class="controls">
          <label>Status<${Select} value=${ticket.status} options=${STATUSES} onChange=${(v) => change(`/tickets/${id}`, { status: v })} /></label>
          <label>Priority<${Select} value=${ticket.priority} options=${PRIORITIES} onChange=${(v) => change(`/tickets/${id}`, { priority: v })} /></label>
          <label>Category<${Select} value=${ticket.category} options=${CATEGORIES} onChange=${(v) => change(`/tickets/${id}`, { category: v })} /></label>
          ${user.role === "admin" ? html`
            <label>Assignee
              <select value=${ticket.assignee_id || ""} onChange=${(e) => e.target.value && change(`/tickets/${id}/assign`, { assignee_id: Number(e.target.value) })}>
                <option value="">Unassigned</option>
                ${users.filter((u) => u.role !== "customer").map((u) => html`<option key=${u.id} value=${u.id}>${u.full_name}</option>`)}
              </select>
            </label>` : html`
            <button type="button" class="secondary" disabled=${ticket.assignee_id === user.id} onClick=${() => change(`/tickets/${id}/assign`, { assignee_id: user.id })}>
              ${ticket.assignee_id === user.id ? "Assigned to you" : "Assign to me"}
            </button>`}
        </div>`}

      <div class="actions">
        <button class="secondary" disabled=${!!busy} onClick=${() => run("sum", async () => setSummary((await api(`/tickets/${id}/summary`)).summary))}>
          ${busy === "sum" ? "Summarizing…" : " Summarize"}
        </button>
        ${staff && html`
          <button class="secondary" disabled=${!!busy} onClick=${() => run("reply", async () => {
            setBody((await api(`/tickets/${id}/suggest-reply`, { method: "POST" })).suggested_reply);
            setInternal(false);
          })}>${busy === "reply" ? "Drafting…" : " Suggest reply"}</button>
          <button class="secondary" disabled=${!!busy} onClick=${() => run("sim", async () => setSimilar(await api(`/tickets/${id}/similar`)))}>
            ${busy === "sim" ? "Searching…" : "Find similar"}
          </button>`}
        ${user.role === "admin" && html`
          <button class="danger" disabled=${!!busy} onClick=${() => window.confirm(`Delete ticket #${id}? This cannot be undone.`) && run("del", async () => {
            await api(`/tickets/${id}`, { method: "DELETE" });
            onChanged();
            onClose();
          })}>Delete</button>`}
      </div>

      ${summary && html`<div class="ai-box"><strong>Summary</strong><p>${summary}</p></div>`}
      ${similar && html`
        <div class="ai-box">
          <strong>Similar tickets</strong>
          ${similar.length ? similar.map((s) => html`<p key=${s.id}>#${s.id} ${s.title} · ${Math.round(s.similarity * 100)}% match · ${label(s.status)}</p>`) : html`<p>None found.</p>`}
        </div>`}

      <h3>Attachments</h3>
      ${files.map((f) => html`
        <p key=${f.id}><button type="button" class="link" onClick=${() => download(f)}>📎 ${f.filename}</button> <small>${Math.ceil(f.size / 1024)} KB</small></p>`)}
      <label>${busy === "upload" ? "Uploading…" : "Add a file (PNG, JPG, GIF, PDF or TXT, up to 5 MB)"}
        <input type="file" accept=".png,.jpg,.jpeg,.gif,.pdf,.txt" disabled=${!!busy} onChange=${upload} />
      </label>

      ${history.length > 0 && html`
        <h3>History</h3>
        <ul class="history">
          ${history.map((e) => html`
            <li key=${e.id}>
              ${label(e.field)}: ${e.field === "assignee"
                ? `${e.old_value || "Unassigned"} → ${e.new_value}`
                : `${label(e.old_value)} → ${label(e.new_value)}`}
              <small> · ${e.actor_name} · ${when(e.created_at)}</small>
            </li>`)}
        </ul>`}

      <h3>Conversation</h3>
      ${!comments.length && html`<p class="muted">No replies yet.</p>`}
      ${comments.map((c) => html`
        <div key=${c.id} class=${`comment ${c.is_internal ? "internal" : ""} ${c.author_id === user.id ? "mine" : ""}`}>
          <small>${author(c.author_id)} · ${when(c.created_at)}${c.is_internal ? " · Internal note" : ""}</small>
          <p>${c.body}</p>
        </div>`)}
      <form onSubmit=${(e) => {
        e.preventDefault();
        run("send", async () => {
          await api(`/tickets/${id}/comments`, { method: "POST", body: { body, is_internal: internal } });
          setBody("");
          await load();
        });
      }}>
        <textarea rows="4" placeholder="Write a reply…" value=${body} onChange=${(e) => setBody(e.target.value)} maxLength="3000" required />
        ${staff && html`<label class="check"><input type="checkbox" checked=${internal} onChange=${(e) => setInternal(e.target.checked)} /> Internal note (hidden from customer)</label>`}
        <button disabled=${!!busy}>${busy === "send" ? "Sending…" : "Send"}</button>
      </form>
    <//>`;
}

function Tickets({ user, users }) {
  const [filters, setFilters] = useState({ q: "", status: "", priority: "", category: "", sort: "newest" });
  const [page, setPage] = useState(1);
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [selected, setSelected] = useState(null);
  const [creating, setCreating] = useState(false);
  const [version, setVersion] = useState(0);
  const reload = () => setVersion((v) => v + 1);
  const set = (k) => (v) => { setFilters((f) => ({ ...f, [k]: v })); setPage(1); };

  useEffect(() => {
    let stale = false;
    const params = new URLSearchParams({ page, size: PAGE_SIZE });
    Object.entries(filters).forEach(([k, v]) => v && params.set(k, v));
    const timer = setTimeout(() => {
      api(`/tickets?${params}`)
        .then((d) => { if (!stale) { setData(d); setError(""); } })
        .catch((e) => !stale && setError(e.message));
    }, 250);
    return () => { stale = true; clearTimeout(timer); };
  }, [filters, page, version]);

  const pages = data ? Math.max(1, Math.ceil(data.total / PAGE_SIZE)) : 1;
  useEffect(() => { if (data && page > pages) setPage(pages); }, [data, page, pages]);

  return html`
    <div class="toolbar">
      <input type="search" placeholder="Search tickets…" value=${filters.q} onChange=${(e) => set("q")(e.target.value)} />
      <${Select} all="All statuses" value=${filters.status} options=${STATUSES} onChange=${set("status")} />
      <${Select} all="All priorities" value=${filters.priority} options=${PRIORITIES} onChange=${set("priority")} />
      <${Select} all="All categories" value=${filters.category} options=${CATEGORIES} onChange=${set("category")} />
      <${Select} name="Sort by" value=${filters.sort} options=${["newest", "oldest", "priority"]} onChange=${set("sort")} />
      <button onClick=${() => setCreating(true)}>+ New ticket</button>
    </div>
    ${error && html`<p class="error">${error}</p>`}
    <div class="list">
      ${!data && html`<p class="muted empty">Loading…</p>`}
      ${data && !data.items.length && html`<p class="muted empty">No tickets found.</p>`}
      ${data?.items.map((t) => html`
        <button key=${t.id} class="row" onClick=${() => setSelected(t.id)}>
          <span class="row-main"><strong>${t.title}</strong><small>#${t.id} · ${when(t.created_at)}</small></span>
          <span class="chips"><${Badge} value=${t.category} /><${Badge} value=${t.priority} /><${Badge} value=${t.status} /></span>
        </button>`)}
    </div>
    <div class="pager">
      <button class="secondary" disabled=${page <= 1} onClick=${() => setPage(page - 1)}>← Prev</button>
      <span class="muted">Page ${page} of ${pages} · ${data?.total ?? 0} tickets</span>
      <button class="secondary" disabled=${page >= pages} onClick=${() => setPage(page + 1)}>Next →</button>
    </div>
    ${creating && html`<${NewTicket} onClose=${() => setCreating(false)} onCreated=${(t) => {
      setCreating(false);
      setSelected(null);
      reload();
      // AI triage runs in the background; refresh once it has had time to finish.
      setTimeout(reload, 2500);
      setTimeout(reload, 8000);
    }} />`}
    ${selected && html`<${TicketDetail} key=${selected} id=${selected} user=${user} users=${users} onClose=${() => setSelected(null)} onChanged=${reload} />`}`;
}

function Dashboard() {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => { api("/analytics/overview").then(setData).catch((e) => setError(e.message)); }, []);
  if (!data) return html`<p class=${error ? "error" : "muted"}>${error || "Loading…"}</p>`;

  const stats = [
    ["Total tickets", data.total_tickets],
    ["Unassigned", data.unassigned],
    ["Open", data.by_status.open || 0],
    ["Avg. resolution", data.avg_resolution_hours == null ? "—" : `${data.avg_resolution_hours} h`],
  ];
  const groups = [["By status", data.by_status, STATUSES], ["By priority", data.by_priority, PRIORITIES],
    ["By category", data.by_category, CATEGORIES], ["By sentiment", data.by_sentiment, ["positive", "neutral", "negative"]]];

  return html`
    <div class="stats">${stats.map(([k, v]) => html`<div key=${k} class="card"><small>${k}</small><b>${v}</b></div>`)}</div>
    <div class="charts">
      ${groups.map(([title, counts, keys]) => {
        const max = Math.max(1, ...Object.values(counts));
        return html`<div key=${title} class="card"><h3>${title}</h3>
          ${keys.map((k) => html`<div key=${k} class="bar"><span>${label(k)}</span><i><u style=${{ width: `${((counts[k] || 0) / max) * 100}%` }} /></i><em>${counts[k] || 0}</em></div>`)}
        </div>`;
      })}
    </div>`;
}

function Users({ user, users, refresh }) {
  const [error, setError] = useState("");
  async function setRole(id, role) {
    try {
      await api(`/auth/users/${id}/role`, { method: "PATCH", body: { role } });
      await refresh();
      setError("");
    } catch (e) { setError(e.message); }
  }
  return html`
    ${error && html`<p class="error">${error}</p>`}
    <div class="list">
      ${users.map((u) => html`
        <div key=${u.id} class="row static">
          <span class="row-main"><strong>${u.full_name}</strong><small>${u.email}</small></span>
          ${u.id === user.id ? html`<${Badge} value=${u.role} />` : html`<${Select} name=${`Role for ${u.full_name}`} value=${u.role} options=${["customer", "agent", "admin"]} onChange=${(r) => setRole(u.id, r)} />`}
        </div>`)}
    </div>`;
}

function App() {
  const [user, setUser] = useState(null);
  const [users, setUsers] = useState([]);
  const [ready, setReady] = useState(false);
  const [tab, setTab] = useState("Tickets");

  const refreshUsers = useCallback(async () => setUsers(await api("/auth/users")), []);
  const loadUser = useCallback(async () => {
    const me = await api("/auth/me");
    if (me.role === "admin") await refreshUsers();
    setUser(me);
  }, [refreshUsers]);
  const logout = useCallback(() => {
    localStorage.removeItem("token");
    setUser(null);
    setUsers([]);
    setTab("Tickets");
  }, []);

  useEffect(() => {
    window.addEventListener("logout", logout);
    (localStorage.getItem("token") ? loadUser() : Promise.resolve()).catch(() => {}).finally(() => setReady(true));
    return () => window.removeEventListener("logout", logout);
  }, [loadUser, logout]);

  if (!ready) return html`<p class="boot">Loading…</p>`;
  if (!user) return html`<${Auth} onLogin=${loadUser} />`;

  const tabs = ["Tickets", ...(user.role !== "customer" ? ["Dashboard"] : []), ...(user.role === "admin" ? ["Users"] : [])];
  return html`
    <nav>
      <strong class="brand">HelpDesk</strong>
      ${tabs.map((t) => html`<button key=${t} class=${`tab ${tab === t ? "active" : ""}`} onClick=${() => setTab(t)}>${t}</button>`)}
      <span class="who">${user.full_name} <${Badge} value=${user.role} /></span>
      <button class="secondary" onClick=${logout}>Sign out</button>
    </nav>
    <main class="page">
      ${tab === "Tickets" && html`<${Tickets} user=${user} users=${users} />`}
      ${tab === "Dashboard" && html`<${Dashboard} />`}
      ${tab === "Users" && html`<${Users} user=${user} users=${users} refresh=${refreshUsers} />`}
    </main>`;
}

createRoot(document.getElementById("root")).render(html`<${App} />`);
