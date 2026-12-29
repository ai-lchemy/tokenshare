import React, {
  createContext,
  useContext,
  useState as state,
  useEffect as effect,
  useRef as ref,
} from "react";
import { createRoot } from "react-dom/client";
import { DockviewReact } from "dockview";
import { Terminal } from "@xterm/xterm";
import { FitAddon } from "@xterm/addon-fit";
import {
  Layers,
  FolderGit2,
  Settings2,
  ChevronDown,
  Plus,
  Monitor,
  Command,
  TerminalSquare,
  Activity,
  ArrowUp,
  ArrowUpRight,
  RefreshCw,
  GitBranch,
  Check,
  Server,
  PanelLeft,
  Paperclip,
  Columns2,
  Play,
  Square,
  ListTodo,
  Waypoints,
  Sparkles,
  SlidersHorizontal,
  ShieldCheck,
  Palette,
  X,
  Boxes,
  Zap,
  Cpu,
  Network,
  Code2,
  MessageSquare,
  ChevronRight,
} from "lucide-react";
import "dockview/dist/styles/dockview.css";
import "@xterm/xterm/css/xterm.css";
import "./style.css";
const themes = ["Obsidian", "Midnight", "Matrix", "Ember", "Porcelain"];
const store = localStorage;
if (location.hash) {
  sessionStorage.token = location.hash.slice(1);
  history.replaceState({}, "", location.pathname);
}
const C = createContext<any>(null),
  use = () => useContext(C);
let toast = (s: string) => {},
  dock: any;
async function call(
  action: string,
  d: any = {},
  stream?: (text: string) => void,
) {
  const r = await fetch("/api/" + action, {
    method: "POST",
    headers: {
      Authorization: "Bearer " + sessionStorage.token,
      "Content-Type": "application/json",
    },
    body: JSON.stringify(d),
  });
  if (stream && r.ok && r.headers.get("content-type")?.includes("text/plain")) {
    const reader = r.body.pipeThrough(new TextDecoderStream()).getReader();
    let text = "";
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      text += value;
      stream(text);
    }
    if (!text) throw Error("Empty inference response");
    return { text };
  }
  const data = await r.json();
  if (!r.ok) throw Error(data.error || "Operation failed");
  return data;
}
window.onunhandledrejection = (e) => toast(e.reason.message);
const uuid = () => crypto.randomUUID().replaceAll("-", "");
const name = (s: string) => s?.split(/[\\/]/).pop() || "Local workspace";
function panel(id: string, title: string, component = id, position?: any) {
  const found = dock.getPanel(id);
  if (found) {
    found.api.setActive();
    return found;
  }
  return dock.addPanel({ id, title, component, position });
}
function initial() {
  dock.clear();
  panel("home", "Workspace");
  panel("queue", "Task queue", "queue", {
    referencePanel: "home",
    direction: "within",
  });
  panel("home", "Workspace");
  panel("log", "Activity", "log", {
    referencePanel: "home",
    direction: "below",
  }).api.setSize({ height: 168 });
  panel("chat", "Planner", "chat", {
    referencePanel: "home",
    direction: "right",
  }).api.setSize({ width: 360 });
}
function App() {
  const [data, set] = state<any>({
      sessions: [],
      events: [],
      repos: [],
      shells: [],
      models: {},
      configured: [],
    }),
    [path, select] = state(store.path || ""),
    [modal, open] = state(""),
    [queue, Q] = state<any>({ tasks: [] }),
    [msg, M] = state(""),
    [theme, T] = state(store.theme || themes[0]),
    [side, S] = state(true),
    [online, O] = state(false),
    [url, U] = state(""),
    [busy, B] = state(false);
  const last = ref(""),
    timer = ref<any>(null);
  toast = (s) => {
    M(s);
    clearTimeout(timer.current);
    timer.current = setTimeout(() => M(""), 7500);
  };
  const refresh = () =>
    call("state")
      .then((d) => {
        set(d);
        O(true);
        if (path && !d.repos.includes(path)) select("");
      })
      .catch((e) => {
        O(false);
        if (e.message.includes("link")) toast(e.message);
      });
  async function load() {
    if (!path) return;
    try {
      const q = await call("queue", { path });
      if (path === last.current) Q(q);
    } catch (e) {
      if (path === last.current) Q({ tasks: [], error: e.message });
    }
  }
  effect(() => {
    store.path = path;
    last.current = path;
    Q({ tasks: [] });
    refresh();
    load();
    const t = setInterval(refresh, 2000),
      u = setInterval(load, 30000);
    return () => {
      clearInterval(t);
      clearInterval(u);
    };
  }, [path]);
  effect(() => {
    store.theme = theme;
    document.documentElement.dataset.theme = theme;
  }, [theme]);
  effect(() => {
    function key(e: KeyboardEvent) {
      if (e.key === "Escape") open("");
      if (e.ctrlKey && e.key === "k") {
        e.preventDefault();
        open("Terminal");
      }
    }
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, []);
  function attach(s: any) {
    panel(
      s.id,
      s.name,
      "term",
      dock.getPanel("home")
        ? { referencePanel: "home", direction: "within" }
        : undefined,
    );
  }
  async function shell(shell: string) {
    const s = await call("shell", { path, shell });
    open("");
    attach(s);
    refresh();
  }
  const ctx = {
    data,
    path,
    queue,
    open,
    shell,
    attach,
    load,
    refresh,
    theme,
    select,
  };
  return (
    <C.Provider value={ctx}>
      <main>
        <header>
          <button onClick={() => S(!side)} title="Toggle sidebar">
            <PanelLeft />
          </button>
          <b className="brand">
            <Layers />
            tokenshare
          </b>
          <span className="sep">/</span>
          <button onClick={() => open("Repositories")}>
            <FolderGit2 />
            {name(path)}
            <ChevronDown />
          </button>
          <i />
          <button onClick={() => open("Inference")}>
            <Server />
            {data.serving ? "Serving" : "Inference"}
          </button>
          <button title="Theme" onClick={() => open("Appearance")}>
            <Palette />
          </button>
          <button title="Settings" onClick={() => open("Settings")}>
            <Settings2 />
          </button>
        </header>
        <div className="body">
          {side && (
            <aside>
              <label>WORKSPACE</label>
              {[
                ["home", "Overview", Boxes],
                ["queue", "Task queue", ListTodo],
                ["chat", "Planner", Sparkles],
                ["log", "Activity", Activity],
              ].map(([id, t, I]: any) => (
                <button key={id} onClick={() => panel(id, t)}>
                  <I />
                  {t}
                  {id === "queue" && (
                    <small>
                      {queue.tasks.filter((i) => i.state === "Pending").length}
                    </small>
                  )}
                </button>
              ))}
              <label>
                REPOSITORIES
                <i />
                <button
                  title="Connect repository"
                  onClick={() => open("Repositories")}
                >
                  <Plus />
                </button>
              </label>
              {data.repos.map((r) => (
                <button
                  key={r}
                  className={r === path ? "chosen" : ""}
                  onClick={() => select(r)}
                >
                  <FolderGit2 />
                  {name(r)}
                </button>
              ))}
              {!data.repos.length && (
                <button className="muted" onClick={() => open("Repositories")}>
                  <Plus />
                  Connect repo
                </button>
              )}
              <label>
                SESSIONS
                <i />
                <button title="New terminal" onClick={() => open("Terminal")}>
                  <Plus />
                </button>
              </label>
              {data.sessions.map((s) => (
                <button
                  key={s.id}
                  title={s.state + " · " + s.path}
                  onClick={() => attach(s)}
                >
                  <em className={s.state} />
                  {s.name}
                </button>
              ))}
              {!data.sessions.length && (
                <div className="sub">No active sessions</div>
              )}
              <i />
              <button onClick={() => open("Permissions")}>
                <ShieldCheck />
                Permissions
              </button>
              <button onClick={() => open("Models")}>
                <Cpu />
                Models
              </button>
            </aside>
          )}
          <div className="dock">
            <DockviewReact
              className="dockview-theme-dark"
              components={components}
              rightHeaderActionsComponent={Actions}
              onReady={(e) => {
                dock = e.api;
                try {
                  if (!store.layout) throw Error();
                  dock.fromJSON(JSON.parse(store.layout));
                } catch {
                  initial();
                }
                dock.onDidLayoutChange(
                  () => (store.layout = JSON.stringify(dock.toJSON())),
                );
              }}
            />
          </div>
        </div>
        <footer>
          <em className={online ? "idle" : "blocked"} />
          {online ? "Connected" : "Offline"}
          <span>·</span>localhost
          <GitBranch />
          {queue.branch || "No branch"}
          <i />
          {data.running || 0} running<span>·</span>
          {theme}
          <span>Ctrl K</span> Terminal
        </footer>
      </main>
      {modal && (
        <div
          className="overlay"
          onMouseDown={(e) => {
            if (e.target === e.currentTarget) open("");
          }}
        >
          <section className="dialog">
            <div className="row">
              <h2>{modal}</h2>
              <i />
              <button onClick={() => open("")}>
                <X />
              </button>
            </div>
            {modal === "Repositories" && (
              <form
                onSubmit={async (e) => {
                  e.preventDefault();
                  B(true);
                  try {
                    const r = await call("connect", { url });
                    await refresh();
                    select(r.path);
                    open("");
                    U("");
                  } finally {
                    B(false);
                  }
                }}
              >
                <p>
                  Connect a trusted Git repository containing
                  tokenshare_tasklist.md. Uses your existing Git credentials.
                </p>
                <input
                  required
                  list="urls"
                  placeholder="Repository URL or local path"
                  value={url}
                  onChange={(e) => U(e.target.value)}
                />
                <datalist id="urls">
                  {data.configured.map((s) => (
                    <option key={s}>{s}</option>
                  ))}
                </datalist>
                <button className="primary" disabled={busy}>
                  {busy ? "Connecting…" : "Connect repository"}
                </button>
              </form>
            )}
            {modal === "Terminal" && (
              <>
                <p>
                  Start an interactive session in{" "}
                  {path || "the Tokenshare directory"}.
                </p>
                {["PowerShell", "Bash", "Codex", "Claude", "OpenCode"].map(
                  (k) => (
                    <button
                      className="option"
                      key={k}
                      disabled={!data.shells.includes(k)}
                      onClick={() => shell(k)}
                    >
                      <TerminalSquare />
                      {k}
                      <i />
                      {data.shells.includes(k) ? (
                        <ArrowUpRight />
                      ) : (
                        "Unavailable"
                      )}
                    </button>
                  ),
                )}
              </>
            )}
            {modal === "Settings" && (
              <>
                {[
                  "Repositories",
                  "Permissions",
                  "Models",
                  "Inference",
                  "Appearance",
                ].map((m) => (
                  <button key={m} className="option" onClick={() => open(m)}>
                    {m}
                    <i />
                    <ChevronRight />
                  </button>
                ))}
                <button
                  className="option"
                  onClick={() => {
                    initial();
                    open("");
                  }}
                >
                  Reset layout
                </button>
              </>
            )}
            {modal === "Appearance" &&
              themes.map((t, j) => (
                <button className="option" key={t} onClick={() => T(t)}>
                  <b
                    style={{
                      color: [
                        "#b29bff",
                        "#38bdf8",
                        "#4ade80",
                        "#fb923c",
                        "#4f46e5",
                      ][j],
                    }}
                  >
                    ●
                  </b>
                  {t}
                  <i />
                  {t === theme && <Check />}
                </button>
              ))}
            {modal === "Permissions" &&
              (path ? (
                <Permissions />
              ) : (
                <button onClick={() => open("Repositories")}>
                  Connect a repository first
                </button>
              ))}
            {modal === "Models" && <Models />}
            {modal === "Inference" && <Relay />}
          </section>
        </div>
      )}
      {msg && (
        <div className="toast" onClick={() => M("")}>
          {msg}
        </div>
      )}
    </C.Provider>
  );
}
function Actions({ group }) {
  const { open } = use();
  return (
    <div className="row">
      <button
        title="Split pane"
        onClick={() =>
          panel(uuid(), "Workspace", "home", {
            referenceGroup: group,
            direction: "right",
          })
        }
      >
        <Columns2 />
      </button>
      <button title="New terminal" onClick={() => open("Terminal")}>
        <Plus />
      </button>
    </div>
  );
}
function Home() {
  const { open, path, queue } = use();
  return (
    <div className="home scroll">
      <div className="welcome">
        <div className="mark">
          <Layers strokeWidth={1.4} />
        </div>
        <label>TOKENSHARE &nbsp; / &nbsp; 02</label>
        <h1>{path ? name(path) : "Your workspace"}</h1>
        <p>
          {path
            ? queue.error ||
              queue.tasks.length + " tasks · " + (queue.branch || "Syncing…")
            : "Connect your code, plan a task or open a shell."}
        </p>
        {[
          [
            FolderGit2,
            path ? "View task queue" : "Connect repository",
            path ? "Queue" : "Repositories",
          ],
          [TerminalSquare, "Open terminal", "Terminal"],
          [SlidersHorizontal, "Configure models", "Models"],
        ].map(([Icon, t, k]: any) => (
          <button
            className="option"
            key={t}
            onClick={() =>
              k === "Queue" ? panel("queue", "Task queue") : open(k)
            }
          >
            <Icon />
            {t}
            <i />
            {k === "Terminal" ? <kbd>Ctrl K</kbd> : <ArrowUpRight />}
          </button>
        ))}
      </div>
    </div>
  );
}
function Log() {
  const { data } = use(),
    [filter, F] = state("");
  return (
    <div className="scroll log">
      <div className="row">
        <em className="idle" />
        Live activity
        <i />
        <input
          placeholder="Filter events"
          value={filter}
          onChange={(e) => F(e.target.value)}
        />
      </div>
      {!data.events.length && <p>Session and task events will appear here.</p>}
      {data.events
        .filter((e) =>
          JSON.stringify(e).toLowerCase().includes(filter.toLowerCase()),
        )
        .map((e, i) => (
          <div className="event" key={i}>
            <span>{e.time}</span>
            <em className={e.state} />
            {e.state} <strong>{e.name}</strong> {e.message}
          </div>
        ))}
    </div>
  );
}
function Term({ api }) {
  const { data, theme } = use(),
    el = ref<HTMLDivElement>(null),
    s = data.sessions.find((x) => x.id === api.id);
  effect(() => {
    if (!s) return;
    const term = new Terminal({
      fontFamily: "Consolas, monospace",
      fontSize: 14,
      cursorBlink: true,
      theme: {
        background: getComputedStyle(document.documentElement)
          .getPropertyValue("--bg")
          .trim(),
        foreground: theme === "Porcelain" ? "#222333" : "#e3e5ed",
      },
    });
    const fit = new FitAddon();
    term.loadAddon(fit);
    term.open(el.current);
    term.focus();
    const ws = new WebSocket("ws://" + location.host + "/terminal/" + s.id);
    const send = (x) => {
      if (ws.readyState === 1) ws.send(JSON.stringify(x));
    };
    function resize() {
      if (el.current?.clientWidth) {
        fit.fit();
        send({ cols: term.cols, rows: term.rows });
      }
    }
    ws.onopen = () => {
      ws.send(sessionStorage.token);
      resize();
    };
    ws.onmessage = (e) => term.write(e.data);
    ws.onclose = () => term.write("\r\n[Detached]");
    term.onData((input) => send({ input }));
    const obs = new ResizeObserver(resize);
    obs.observe(el.current);
    return () => {
      obs.disconnect();
      ws.close();
      term.dispose();
    };
  }, [s?.id, theme]);
  if (!s) return <p>Session unavailable. Open a new terminal.</p>;
  return (
    <div className="stack">
      <div className="row tools">
        <em className={s.state} />
        {s.state}
        <i />
        <button onClick={() => call("stop", { id: s.id })}>
          <Square />
          Stop
        </button>
      </div>
      <div className="term" ref={el} />
    </div>
  );
}
function Queue() {
  const { path, queue, load, open } = use(),
    [draft, D] = state<any>(null);
  if (!path) return <Home />;
  return (
    <div className="scroll pad">
      <div className="row">
        <h2>Tasks</h2>
        <GitBranch />
        {queue.branch}
        <i />
        <button onClick={load}>
          <RefreshCw />
        </button>
        <button
          className="primary"
          disabled={!queue.branch}
          onClick={() => D({ title: "", body: "", id: uuid() })}
        >
          <Plus />
          Task
        </button>
      </div>
      {queue.error && (
        <>
          <p>{queue.error}</p>
          {queue.error.includes("Expected one") && (
            <div className="row">
              {[null, false, true].map((dedicated) => (
                <button
                  key={String(dedicated)}
                  className="option"
                  onClick={async () => {
                    if (confirm("Commit and push a new empty queue?")) {
                      await call("initialize", { path, dedicated });
                      load();
                    }
                  }}
                >
                  {dedicated === null
                    ? "Create automatically"
                    : dedicated
                      ? "Create on tokenshare"
                      : "Create on default branch"}
                </button>
              ))}
            </div>
          )}
        </>
      )}
      {draft && <TaskForm item={draft} done={() => D(null)} />}
      {["Pending", "WIP", "Done"].map((st) => (
        <div key={st}>
          <label>
            {st.toUpperCase()} ·{" "}
            {queue.tasks.filter((i) => i.state === st).length}
          </label>
          {queue.tasks
            .filter((i) => i.state === st)
            .map((i) => (
              <details key={i.id}>
                <summary>{i.title}</summary>
                <pre>{i.body}</pre>
                {i.claim && <p>Claim {i.claim}</p>}
                {st === "Pending" && (
                  <button
                    onClick={async () => {
                      if (
                        confirm(
                          "Sign and push approval for this exact revision? Providers who trust your signing key may execute it unattended.",
                        )
                      ) {
                        await call("sign", { path, revision: i.revision });
                        toast("Signed approval published");
                      }
                    }}
                  >
                    <ShieldCheck />
                    Sign approval for providers
                  </button>
                )}
                {st === "Pending" && (
                  <button
                    onClick={async () => {
                      if (
                        confirm(
                          "Run these instructions natively on this computer?",
                        )
                      ) {
                        await call("run", { path, revision: i.revision });
                        toast("Starting task");
                        setTimeout(load, 3000);
                      }
                    }}
                  >
                    <Play />
                    Approve & run
                  </button>
                )}
              </details>
            ))}
        </div>
      ))}
    </div>
  );
}
function TaskForm({ item, done }) {
  const { path, load, queue } = use(),
    [v, V] = state(item),
    [busy, B] = state(false);
  return (
    <form
      onSubmit={async (e) => {
        e.preventDefault();
        B(true);
        try {
          await call("submit", { ...v, path });
          done();
          load();
          toast("Added to queue");
        } finally {
          B(false);
        }
      }}
    >
      <input
        required
        placeholder="Task title"
        value={v.title}
        onChange={(e) => V({ ...v, title: e.target.value })}
      />
      <textarea
        required
        placeholder="Requirements and tests"
        value={v.body}
        onChange={(e) => V({ ...v, body: e.target.value })}
      />
      <div className="row">
        <button disabled={!path || busy || !queue.branch} className="primary">
          Queue task
        </button>
        <button type="button" onClick={done}>
          Dismiss
        </button>
      </div>
    </form>
  );
}

function fields(c, set) {
  return (key, label, choices?: string[], type = "text") => {
    const attr = {
      value: c[key] ?? "",
      onChange: (e) => set({ ...c, [key]: e.target.value }),
    };
    return (
      <div className="field" key={key}>
        <span>{label}</span>
        {choices ? (
          <select {...attr}>
            {choices.map((x) => (
              <option key={x}>{x}</option>
            ))}
          </select>
        ) : type === "area" ? (
          <textarea {...attr} />
        ) : type === "check" ? (
          <input
            type="checkbox"
            checked={!!c[key]}
            onChange={(e) => set({ ...c, [key]: e.target.checked })}
          />
        ) : (
          <input type={type} {...attr} />
        )}
      </div>
    );
  };
}
function Permissions() {
  const { path, open, load, select, refresh } = use(),
    [v, V] = state<any>(null);
  effect(() => {
    call("preferences", { path }).then((d) =>
      V({ agent: "Codex", limit: 1, ...d }),
    );
  }, [path]);
  if (!v) return null;
  const f = fields(v, V);
  return (
    <form
      onSubmit={async (e) => {
        e.preventDefault();
        await call("configure", { path, cfg: v });
        open("");
        load();
      }}
    >
      <p>
        {name(path)} · Native tasks and tests can access your machine. Only
        enable projects you trust.
      </p>
      {f("trusted", "Trust project for native runs", null, "check")}
      {f("branch", "Queue branch · blank for automatic")}
      {f("agent", "Coding agent", ["Codex", "Claude", "OpenCode"])}
      {f("test", "Test command")}
      {f("limit", "Parallel agents · 1–16", null, "number")}
      {f(
        "members",
        "Privileged group · one profile and verified GPG fingerprint per line",
        null,
        "area",
      )}
      {f("monitor", "Run verified submissions unattended", null, "check")}
      {f("auto", "Automatically publish planner drafts", null, "check")}
      {f(
        "repair",
        "Allow automatic Smart repairs with code context · free/local only",
        null,
        "check",
      )}
      <button className="primary">Save permissions</button>
      <button
        type="button"
        onClick={async () => {
          if (
            confirm("Disconnect and clear permissions? Local files will stay.")
          ) {
            await call("disconnect", { path });
            select("");
            open("");
            refresh();
          }
        }}
      >
        Disconnect repository
      </button>
    </form>
  );
}
function Models() {
  const [ranking, rank] = state<any[]>([]);
  const [testing, testingNow] = state(false);
  const { data, refresh, open } = use(),
    [v, V] = state(data.models),
    [lists, L] = state<any>({});
  return (
    <form
      onSubmit={async (e) => {
        e.preventDefault();
        await call("models", structuredClone(v));
        refresh();
        open("");
      }}
    >
      <p>
        API keys are stored in the OS keyring. Save a key before loading its
        model list. CLI options use existing sign-ins.
      </p>
      <button
        type="button"
        disabled={testing}
        className="option"
        onClick={async () => {
          if (
            !confirm(
              "Send a sample search feature prompt to up to three free OpenRouter models using your saved key? No repository content is included.",
            )
          )
            return;
          testingNow(true);
          try {
            rank(await call("benchmark"));
          } finally {
            testingNow(false);
          }
        }}
      >
        {testing ? "Comparing models…" : "Compare free OpenRouter models"}
      </button>
      {ranking.length > 0 && (
        <div>
          <p>
            Ordered by response time. The score counts two test requirements and
            empty-result coverage.
          </p>
          {ranking.map((r) => (
            <p key={r.model}>
              {r.model} · {r.seconds}s · {r.score}/3
            </p>
          ))}
          <button
            type="button"
            className="option"
            onClick={() => {
              const slot = (model) => ({
                provider: "OpenRouter",
                model,
                url: "",
              });
              V({
                Fast: slot(ranking[0].model),
                Smart: slot(
                  [...ranking].sort((a, b) => b.score - a.score)[0].model,
                ),
              });
            }}
          >
            Use fastest and highest scoring
          </button>
        </div>
      )}
      {["Fast", "Smart"].map((k) => {
        const c = v[k],
          set = (x) => V({ ...v, [k]: x }),
          f = fields(c, set);
        if (!c) return null;
        return (
          <div key={k}>
            <h3>{k}</h3>
            <select
              value={c.provider}
              onChange={(e) =>
                set({ provider: e.target.value, url: "", model: "" })
              }
            >
              {[
                "OpenRouter",
                "OpenAI",
                "Anthropic",
                "Gemini",
                "Ollama",
                "LM Studio",
                "Chat Completions",
                "Responses",
                "Borrowed",
                "Codex",
                "Claude",
                "OpenCode",
              ].map((x) => (
                <option key={x}>{x}</option>
              ))}
            </select>
            {c.provider === "Ollama" && (
              <p>
                Start Ollama on port 11434. In a terminal run{" "}
                <code>ollama pull &lt;model&gt;</code> with your chosen model,
                then load the list.
              </p>
            )}
            {c.provider === "LM Studio" && (
              <p>
                Load a model in LM Studio, start the local server on port 1234,
                then load the list.
              </p>
            )}
            {["Chat Completions", "Responses", "Borrowed"].includes(
              c.provider,
            ) && f("url", "API base URL including /v1")}
            {!["Codex", "Claude", "OpenCode", "Ollama", "LM Studio"].includes(
              c.provider,
            ) &&
              f(
                "key",
                "API key · leave blank to keep existing",
                null,
                "password",
              )}
            <div className="row">
              <input
                list={k}
                value={c.model}
                onChange={(e) => set({ ...c, model: e.target.value })}
                placeholder={
                  c.provider === "OpenRouter"
                    ? "Automatic · free models"
                    : "Model ID"
                }
              />
              <button
                type="button"
                onClick={async () => {
                  const l = await call("catalog", c);
                  L({ ...lists, [k]: l });
                  if (l.length) set({ ...c, model: l[0] });
                  else toast("Enter a model manually");
                }}
              >
                Load list
              </button>
            </div>
            <datalist id={k}>
              {lists[k]?.map((id) => (
                <option key={id}>{id}</option>
              ))}
            </datalist>
            {c.provider === "OpenRouter" && (
              <>
                {f(
                  "allowPaid",
                  "Allow paid Auto requests with confirmation",
                  null,
                  "check",
                )}
                {c.allowPaid &&
                  f(
                    "budget",
                    "Daily Auto ceiling in USD · includes both slots",
                  )}
              </>
            )}
          </div>
        );
      })}
      <button className="primary">Save models</button>
    </form>
  );
}
function Relay() {
  const { data, refresh } = use(),
    [v, V] = state({ role: "Fast", host: "127.0.0.1", port: 9443, limit: 1 }),
    [token, K] = state("");
  const f = fields(v, V);
  return (
    <form
      onSubmit={async (e) => {
        e.preventDefault();
        const r = await call("relay", { ...v, enable: !data.serving });
        K(r.token || "");
        setTimeout(refresh, 500);
      }}
    >
      <p>
        Share an authorized Ollama, LM Studio or Chat Completions model over a
        separate HTTPS endpoint. The controller stays local.
      </p>
      {f("role", "Model slot", ["Fast", "Smart"])}
      {f("host", "Bind address")}
      {f("port", "Port")}
      {f("limit", "Concurrent requests")}
      {f("cert", "TLS certificate file")}
      {f("keyfile", "TLS key file")}
      {token && (
        <>
          <p>Copy this access token now. Stopping the endpoint revokes it.</p>
          <input readOnly value={token} />
        </>
      )}
      <button className="primary">
        {data.serving ? "Stop sharing" : "Start sharing"}
      </button>
    </form>
  );
}
function Planner() {
  const { path } = use();
  return <Chat key={path} />;
}
function Chat() {
  const { data, path, open, load } = use(),
    [role, R] = state("Fast"),
    [input, I] = state(""),
    [history, H] = state<any[]>([]),
    [drafts, D] = state<any[]>([]),
    [busy, B] = state(false),
    [files, F] = state<string[]>([]),
    [attached, A] = state(""),
    [last, L] = state(""),
    [cap, Cap] = state(0),
    [used, Used] = state(0),
    [partial, Partial] = state("");
  const end = ref<HTMLDivElement>(null);
  effect(() => {
    end.current?.scrollIntoView();
  }, [history, busy]);
  async function ask(draft = false) {
    if (!input.trim() && !draft) return;
    if (
      draft &&
      path &&
      (await call("preferences", { path })).auto &&
      !confirm(
        "Automatic publishing is enabled. Generate and publish these tasks to " +
          name(path) +
          "?",
      )
    )
      return;
    let choice = role === "Auto" ? "Fast" : role;
    if (
      role === "Auto" &&
      used < cap &&
      (input.length > 500 || draft || attached) &&
      confirm("Use one Smart request for this task?")
    )
      choice = "Smart";
    const c = data.models[choice],
      dest = JSON.stringify(c);
    if (
      role === "Auto" &&
      !(
        (c.provider === "OpenRouter" &&
          (!c.model || c.model.endsWith(":free"))) ||
        ["LM Studio", "Ollama"].includes(c.provider)
      )
    ) {
      if (c.provider !== "OpenRouter" || !c.allowPaid)
        throw Error(
          "Auto is limited to free or local models. Enable paid Auto requests in Models or choose a slot directly.",
        );
      if (!confirm(choice + " may incur charges. Authorize this one request?"))
        return;
    }
    const text = (
      input +
      (draft
        ? "\nDraft tasks now. Return a JSON array with title and body fields."
        : "") +
      (attached ? "\n" + attached : "")
    ).trim();
    if (
      (last !== dest || attached) &&
      !confirm(
        "Send this conversation to " +
          (c.url || c.provider) +
          " · " +
          (c.model || "default") +
          "?\n\n" +
          [...history.map((h) => h.content), text].join("\n").slice(-1800),
      )
    )
      return;
    const messages = [...history, { role: "user", content: text }];
    B(true);
    try {
      if (role === "Auto" && choice === "Smart") Used(used + 1);
      const reply = await call(
        "chat",
        { role: choice, expected: c, messages, auto: role === "Auto" },
        Partial,
      );
      H([...messages, { role: "assistant", content: reply.text }]);
      L(dest);
      A("");
      I("");
      if (draft) {
        const arr = JSON.parse(
          reply.text.replace(/^```(?:json)?|```$/g, "").trim(),
        );
        if (
          !Array.isArray(arr) ||
          !arr.every(
            (x) => typeof x.title === "string" && typeof x.body === "string",
          )
        )
          throw Error("Invalid proposal. Ask for a revised task list.");
        const tasks = arr.map((x) => ({
          title: x.title,
          body: x.body,
          id: uuid(),
        }));
        D(tasks);
        if (path && (await call("preferences", { path })).auto) {
          for (const task of tasks) {
            await call("submit", { ...task, path });
            D((old) => old.filter((x) => x.id !== task.id));
          }
          load();
          toast("Tasks published");
        }
      }
    } finally {
      B(false);
      Partial("");
    }
  }
  const c = data.models[role === "Auto" ? "Fast" : role];
  return (
    <div className="stack">
      <div className="row tools">
        <Zap />
        <select value={role} onChange={(e) => R(e.target.value)}>
          {["Fast", "Smart", "Auto"].map((s) => (
            <option key={s}>{s}</option>
          ))}
        </select>
        <span className="truncate">{c?.model || c?.provider}</span>
        <i />
        <button title="Configure models" onClick={() => open("Models")}>
          <Settings2 />
        </button>
      </div>
      {role === "Auto" && (
        <div className="row tools">
          Smart request limit
          <input
            type="number"
            min="0"
            value={cap}
            onChange={(e) => Cap(+e.target.value)}
          />
          {used} used
        </div>
      )}
      <div className="scroll chat">
        {!history.length && (
          <>
            <div className="spark">
              <Sparkles />
            </div>
            <h2>What are we building?</h2>
            <p>Explore an idea, review a file or turn a plan into tasks.</p>
            {[
              "Plan a new feature",
              "Suggest improvements",
              "Break work into tasks",
            ].map((x) => (
              <button className="suggest" key={x} onClick={() => I(x + ": ")}>
                {x}
                <ArrowUpRight />
              </button>
            ))}
          </>
        )}
        {history.map((h, i) => (
          <pre className={h.role} key={i}>
            {h.content}
          </pre>
        ))}
        {drafts.map((item) => (
          <TaskForm
            key={item.id}
            item={item}
            done={() => D(drafts.filter((x) => x !== item))}
          />
        ))}
        {busy && (partial ? <pre>{partial}</pre> : <p>Thinking…</p>)}
        <div ref={end} />
      </div>
      {files.length > 0 && (
        <select
          onChange={async (e) => {
            const file = e.target.value;
            if (file) A(file + "\n" + (await call("file", { path, file })));
            F([]);
          }}
        >
          <option value="">Attach a file…</option>
          {files.map((x) => (
            <option key={x}>{x}</option>
          ))}
        </select>
      )}
      <div className="compose">
        {attached && (
          <button onClick={() => A("")}>
            {attached.split("\n")[0]}
            <X />
          </button>
        )}
        <textarea
          value={input}
          placeholder="Message planner…"
          onChange={(e) => I(e.target.value)}
          onKeyDown={(e) => {
            if (!e.shiftKey && e.key === "Enter" && !busy) {
              e.preventDefault();
              ask();
            }
          }}
        />
        <div className="row">
          <button
            title="Attach repository file"
            disabled={!path}
            onClick={async () => F(await call("files", { path }))}
          >
            <Paperclip />
          </button>
          <button disabled={busy} onClick={() => ask(true)}>
            Draft tasks
          </button>
          <i />
          <button
            title="Send"
            className="primary"
            disabled={busy || !input.trim()}
            onClick={() => ask()}
          >
            <ArrowUp />
          </button>
        </div>
      </div>
    </div>
  );
}
function ScopedQueue() {
  const { path } = use();
  return <Queue key={path} />;
}
const components = {
  home: Home,
  queue: ScopedQueue,
  log: Log,
  term: Term,
  chat: Planner,
};
createRoot(document.getElementById("root")!).render(<App />);
