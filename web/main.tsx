import React, {
  createContext,
  useContext,
  useState as state,
  useEffect as effect,
  useRef as ref,
} from "react";
import { createRoot } from "react-dom/client";
import { DockviewReact, DockviewDefaultTab } from "dockview";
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
  Bot,
  Archive,
  ArrowUpRight,
  RefreshCw,
  GitBranch,
  Check,
  Server,
  PanelLeft,
  Columns2,
  Play,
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
const showModels = location.search === "?models";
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
function Tab(props) {
  const { menuFor, closeTab } = use();
  return (
    <DockviewDefaultTab
      {...props}
      onContextMenu={(e) => menuFor(e, props.api.id)}
      closeActionOverride={() => closeTab(props.api.id)}
    />
  );
}

function panel(id: string, title: string, component = id, position?: any) {
  const found = dock.getPanel(id);
  if (found) {
    found.api.setActive();
    return found;
  }
  return dock.addPanel({
    id,
    title: store["title:" + id] || title,
    component,
    position,
  });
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
  panel("agents", "Agents", "agents", {
    referencePanel: "home",
    direction: "within",
  });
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
    [modal, open] = state(showModels ? "Models" : ""),
    [queue, Q] = state<any>({ tasks: [] }),
    [msg, M] = state(""),
    [theme, T] = state(store.theme || themes[0]),
    [side, S] = state(true),
    [online, O] = state(false),
    [url, U] = state(""),
    [busy, B] = state(false);
  const lastController = ref(false);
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
        d.sessions = d.sessions.filter((s) => !store["closed:" + s.id]);
        set(d);
        // A controller restart invalidates the old terminal IDs, but live tabs
        // should survive ordinary refreshes and the Planner layout migration.
        if (dock && !lastController.current) {
          lastController.current = true;
          for (const p of [...dock.panels]) {
            if (
              p.api.component === "term" &&
              !d.sessions.some((s) => s.id === p.id)
            )
              p.api.close();
          }
        }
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
  const [connectError, report] = state("");
  async function connectRepo() {
    if (busy) return;
    B(true);
    report("");
    try {
      const r = await call("connect", {
        url: url.trim().replace("https\\://", "https://"),
      });
      await refresh();
      select(r.path);
      open("");
      U("");
    } catch (e) {
      report(
        /could not read Username|authentication failed|terminal prompts disabled|repository not found/i.test(
          e.message,
        )
          ? "Git couldn’t access this repository. Sign in below and check that your account has access."
          : e.message,
      );
    } finally {
      B(false);
    }
  }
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
    if (path && ["Codex", "OpenCode", "Claude", "Pi"].includes(shell)) {
      const row = await call("agent-info", { agent: shell });
      if (
        row.skill !== "Current" &&
        confirm(
          "Install the latest Tokenshare skill for " +
            shell +
            "? This enables queue submissions and review. Existing edits will be backed up.",
        )
      )
        await call("setup", { agent: shell, step: "skill" });
    }
    const s = await call("shell", { path, shell });
    if (s.warning) toast(s.warning);
    open("");
    attach(s);
    refresh();
  }
  const [menu, showMenu] = state<any>(null);
  function menuFor(e, id) {
    e.preventDefault();
    showMenu({
      id,
      x: Math.max(0, Math.min(e.clientX, innerWidth - 184)),
      y: Math.max(0, Math.min(e.clientY, innerHeight - 220)),
    });
  }
  effect(() => {
    if (!menu) return;
    function dismiss(e) {
      if (
        e.type === "keydown"
          ? e.key === "Escape"
          : !e.target.closest?.(".tab-menu")
      )
        showMenu(null);
    }
    window.addEventListener("pointerdown", dismiss, true);
    window.addEventListener("keydown", dismiss);
    return () => {
      window.removeEventListener("pointerdown", dismiss, true);
      window.removeEventListener("keydown", dismiss);
    };
  }, [menu]);
  const sessionFor = (id) => data.sessions.find((s) => s.id === id);
  function rename(id) {
    showMenu(null);
    const api = dock.getPanel(id)?.api;
    const title = prompt(
      "Rename tab",
      store["title:" + id] || api?.title || sessionFor(id)?.name,
    )?.trim();
    if (!title) return;
    store["title:" + id] = title;
    api?.setTitle(title);
    store.layout = JSON.stringify(dock.toJSON());
  }
  async function closeTab(id) {
    showMenu(null);
    const s = sessionFor(id);
    if (s) {
      if (
        s.state !== "stopped" &&
        !confirm(
          "End " +
            (store["title:" + id] || s.name) +
            " and close its session? Running work will be interrupted.",
        )
      )
        return;
      if (data.canCloseSessions) {
        await call("close-session", { id });
      } else {
        // Controllers started before this build still own their live terminals.
        if (s.state !== "stopped") {
          await call("stop", { id });
          const latest = await call("state");
          if (
            latest.sessions.some(
              (item) => item.id === id && item.state !== "stopped",
            )
          )
            throw Error("Session is still stopping. Try closing again.");
        }
        store["closed:" + id] = "1";
      }
      delete store["title:" + id];
      refresh();
    }
    dock.getPanel(id)?.api.close();
    store.layout = JSON.stringify(dock.toJSON());
  }
  const ctx = {
    menuFor,
    closeTab,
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
        {menu && (
          <div
            className="tab-menu"
            role="group"
            aria-label="Tab actions"
            style={{ left: menu.x, top: menu.y }}
          >
            <button autoFocus onClick={() => rename(menu.id)}>
              Rename
            </button>
            {sessionFor(menu.id) && dock.getPanel(menu.id) && (
              <button
                onClick={() => {
                  dock.getPanel(menu.id)?.api.close();
                  showMenu(null);
                }}
              >
                Detach
              </button>
            )}
            {sessionFor(menu.id)?.agent &&
              sessionFor(menu.id).state !== "stopped" && (
                <>
                  <button
                    role="menuitemcheckbox"
                    aria-checked={sessionFor(menu.id).push}
                    title="Push all committed changes on this branch after a verified merge"
                    onClick={async () => {
                      const enabled = !sessionFor(menu.id).push;
                      if (
                        enabled &&
                        !confirm(
                          "Automatically push all pending commits on " +
                            sessionFor(menu.id).target +
                            " after this session passes review? This includes commits from other sessions.",
                        )
                      )
                        return;
                      showMenu(null);
                      await call("auto-push", { id: menu.id, enabled });
                      refresh();
                    }}
                  >
                    {sessionFor(menu.id).push ? "✓ " : ""}Automatic push
                  </button>
                  {sessionFor(menu.id).checking && (
                    <button
                      onClick={async () => {
                        showMenu(null);
                        await call("cancel-review", { id: menu.id });
                        refresh();
                      }}
                    >
                      Stop review
                    </button>
                  )}
                </>
              )}
            <button onClick={() => closeTab(menu.id)}>
              {sessionFor(menu.id) ? "Close session" : "Close tab"}
            </button>
          </div>
        )}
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
                ["agents", "Agents", Sparkles],
                ["log", "Activity", Activity],
              ].map(([id, t, I]: any) => (
                <button
                  key={id}
                  onContextMenu={(e) => menuFor(e, id)}
                  onClick={() => panel(id, t)}
                >
                  <I />
                  <span className="truncate">{store["title:" + id] || t}</span>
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
                <div
                  className="session-row"
                  key={s.id}
                  onContextMenu={(e) => menuFor(e, s.id)}
                >
                  <button
                    title={[s.state, s.path, s.warning, s.review?.stage]
                      .filter(Boolean)
                      .join(" · ")}
                    onClick={() => attach(s)}
                  >
                    <em className={s.state} />
                    <span className="truncate">
                      {store["title:" + s.id] || s.name}
                      {s.agent && (
                        <span className="session-note">
                          {s.push ? "↑ " : ""}
                          {s.review?.stage ||
                            (s.isolated ? "Worktree" : "Original checkout")}
                        </span>
                      )}
                    </span>
                  </button>
                  <button
                    title="Close session"
                    aria-label={"Close " + (store["title:" + s.id] || s.name)}
                    onClick={() => closeTab(s.id)}
                  >
                    <X />
                  </button>
                </div>
              ))}
              {data.workers?.map((w) => (
                <button
                  key={w.id}
                  title={w.title}
                  onClick={async () => {
                    if (confirm("Stop this queue job and retain its worktree?"))
                      await call("stop-worker", w);
                  }}
                >
                  <X />
                  Stop <span className="truncate">{w.title}</span>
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
              defaultTabComponent={Tab}
              components={components}
              rightHeaderActionsComponent={Actions}
              onReady={(e) => {
                dock = e.api;
                try {
                  if (!store.layout) throw Error();
                  const layout = JSON.parse(store.layout);
                  dock.fromJSON(layout);
                  const legacy = dock.getPanel("chat");
                  if (legacy) {
                    legacy.api.close();
                    panel(
                      "agents",
                      "Agents",
                      "agents",
                      dock.getPanel("home")
                        ? { referencePanel: "home", direction: "within" }
                        : undefined,
                    );
                    store.layout = JSON.stringify(dock.toJSON());
                  }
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
                  await connectRepo();
                }}
              >
                <p>
                  Connect a trusted Git repository. For a private project, paste
                  its HTTPS URL and choose Sign in &amp; connect.
                </p>
                <input
                  required
                  list="urls"
                  placeholder="Repository URL or local path"
                  value={url}
                  onChange={(e) => {
                    report("");
                    U(e.target.value);
                  }}
                />
                <datalist id="urls">
                  {data.configured.map((s) => (
                    <option key={s}>{s}</option>
                  ))}
                </datalist>
                {connectError && <p role="alert">{connectError}</p>}
                <button className="primary" disabled={busy}>
                  {busy ? "Connecting…" : "Connect repository"}
                </button>
                <GitAccounts url={url} retry={connectRepo} />
              </form>
            )}
            {modal === "Terminal" && (
              <>
                <p>
                  Start an interactive session in{" "}
                  {path || "the Tokenshare directory"}.
                </p>
                {[
                  "PowerShell",
                  "Bash",
                  "Codex",
                  "Claude",
                  "OpenCode",
                  "Pi",
                ].map((k) => (
                  <button
                    className="option"
                    key={k}
                    disabled={!data.shells.includes(k)}
                    onClick={() => shell(k)}
                  >
                    <TerminalSquare />
                    {k}
                    <i />
                    {data.shells.includes(k) ? <ArrowUpRight /> : "Unavailable"}
                  </button>
                ))}
              </>
            )}
            {modal === "Git accounts" && <GitAccounts />}
            {modal === "Prune old worktrees" && <Worktrees />}
            {modal === "Settings" && (
              <>
                {[
                  "Repositories",
                  "Git accounts",
                  "Permissions",
                  "Models",
                  "Inference",
                  "Appearance",
                  "Prune old worktrees",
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
            {modal === "Models" && data.models.Fast && data.models.Smart && (
              <Models />
            )}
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
          [Bot, "Open agents", "Agents"],
          [TerminalSquare, "Open terminal", "Terminal"],
          [SlidersHorizontal, "Configure models", "Models"],
        ].map(([Icon, t, k]: any) => (
          <button
            className="option"
            key={t}
            onClick={() =>
              k === "Queue"
                ? panel("queue", "Task queue")
                : k === "Agents"
                  ? panel("agents", "Agents")
                  : open(k)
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
      V({
        agent: "Codex",
        limit: 1,
        ...d,
        test: d.test || (d.detected?.length === 1 ? d.detected[0] : ""),
      }),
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
      {f("agent", "Coding agent", ["Codex", "Claude", "OpenCode", "Pi"])}
      {f("agentModel", "Queue model ID (optional)")}
      {f("test", "Test command")}
      {v.detected?.map((cmd) => (
        <button type="button" key={cmd} onClick={() => V({ ...v, test: cmd })}>
          Detected · {cmd}
        </button>
      ))}
      {f("tester", "Independent tester", [
        "",
        "Codex",
        "Claude",
        "OpenCode",
        "Pi",
      ])}
      {f("reviewModel", "Reviewer model ID (optional)")}
      <p>
        Leave the tester blank to use a fresh session of the implementing agent.
        Choose only providers authorized to read this repository. Review repeats
        until it passes, you stop it or usage runs out.
      </p>
      {f("limit", "Parallel agents · 1–16", null, "number")}
      {f(
        "members",
        "Privileged group · one profile and verified GPG fingerprint per line",
        null,
        "area",
      )}
      {f("monitor", "Run verified submissions unattended", null, "check")}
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
function CodexLogin({ slots, choose, update }) {
  const [status, setStatus] = state("Checking Codex…");
  const [busy, setBusy] = state(false);
  const [connected, setConnected] = state(false);
  async function checkLogin(login = false) {
    setBusy(true);
    update({});
    if (login)
      setStatus("Complete sign-in in the browser on the controller computer.");
    try {
      const result = await call(login ? "codex-login" : "codex-status");
      setConnected(result.connected);
      setStatus(
        result.connected
          ? "Connected with ChatGPT"
          : "ChatGPT sign-in required",
      );
      if (result.connected) {
        const models = await call("codex-models");
        update(models);
        setStatus(
          "Connected with ChatGPT · " + Object.keys(models).length + " models",
        );
      }
    } catch (error) {
      setStatus(String(error));
    } finally {
      setBusy(false);
    }
  }
  effect(() => {
    void checkLogin();
  }, []);
  return (
    <div className="oauth">
      <h3>ChatGPT · Codex OAuth</h3>
      <p>
        Use your plan’s Codex allowance without an API key. Choose a slot below,
        then select its model and save.
      </p>
      <p role="status">{status}</p>
      {!connected && (
        <button type="button" disabled={busy} onClick={() => checkLogin(true)}>
          Sign in with ChatGPT
        </button>
      )}
      <button type="button" disabled={busy} onClick={() => checkLogin()}>
        {connected ? "Refresh models" : "Check login"}
      </button>
      {["Fast", "Smart"].map((k) => (
        <button
          type="button"
          key={k}
          disabled={slots[k].provider === "Codex OAuth"}
          onClick={() => choose(k)}
        >
          {slots[k].provider === "Codex OAuth"
            ? k + " selected"
            : "Use for " + k}
        </button>
      ))}
    </div>
  );
}
function Models() {
  const [models, update] = state<Record<string, string>>({});
  const [ranking, rank] = state<any[]>([]);
  const [testing, testingNow] = state(false);
  const { data, refresh, open } = use(),
    [v, V] = state(data.models),
    [lists, L] = state<any>({});
  return (
    <form
      onSubmit={async (e) => {
        e.preventDefault();
        const result = await call("models", structuredClone(v));
        if (result.sessionOnly)
          toast(
            "Keyring unavailable. OpenAI key kept only until the controller stops.",
          );
        refresh();
        open("");
      }}
    >
      <CodexLogin
        slots={v}
        update={update}
        choose={(k) =>
          V({ ...v, [k]: { provider: "Codex OAuth", url: "", model: "" } })
        }
      />
      <p>
        OpenAI slots share one key. If the OS keyring is unavailable, the OpenAI
        key lasts until the controller stops. Save other providers’ keys before
        loading their lists. CLI options use existing sign-ins.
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
              aria-label={k + " provider"}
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
                "Codex OAuth",
                "Codex",
                "Claude",
                "OpenCode",
              ].map((x) => (
                <option key={x}>{x}</option>
              ))}
            </select>
            {c.provider === "Codex OAuth" ? (
              <label>
                {k} · ChatGPT model
                <select
                  aria-label={k + " ChatGPT model"}
                  value={c.model}
                  onChange={(e) => set({ ...c, model: e.target.value })}
                >
                  <option value="">Codex default</option>
                  {c.model && !models[c.model] && (
                    <option value={c.model}>
                      {c.model} (saved, not listed)
                    </option>
                  )}
                  {Object.entries(models).map(([id, label]) => (
                    <option key={id} value={id}>
                      {label}
                    </option>
                  ))}
                </select>
              </label>
            ) : (
              <>
                {c.provider === "Ollama" && (
                  <p>
                    Start Ollama on port 11434. In a terminal run{" "}
                    <code>ollama pull &lt;model&gt;</code> with your chosen
                    model, then load the list.
                  </p>
                )}
                {c.provider === "LM Studio" && (
                  <p>
                    Load a model in LM Studio, start the local server on port
                    1234, then load the list.
                  </p>
                )}
                {["Chat Completions", "Responses", "Borrowed"].includes(
                  c.provider,
                ) && f("url", "API base URL including /v1")}
                {![
                  "Codex",
                  "Claude",
                  "OpenCode",
                  "Ollama",
                  "LM Studio",
                ].includes(c.provider) &&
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
                      const l = await call(
                        "catalog",
                        c.provider === "OpenAI"
                          ? {
                              ...c,
                              key:
                                c.key ||
                                [v.Fast, v.Smart].find(
                                  (x) => x.provider === "OpenAI" && x.key,
                                )?.key,
                            }
                          : c,
                      );
                      L({ ...lists, [k]: l });
                      if (c.provider === "OpenAI")
                        toast(
                          l.length +
                            " models loaded. Enter or select a chat model.",
                        );
                      else if (l.length) set({ ...c, model: l[0] });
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
              </>
            )}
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
const displayAgent = (id: string) => (id === "Claude" ? "Claude Code" : id);
function Agents() {
  const { data, path, open, shell, attach } = use();
  const [rows, setRows] = state<any[]>([]),
    [busy, setBusy] = state(""),
    [note, setNote] = state("");
  async function update(agent = "", step = "") {
    if (
      step === "install" &&
      !confirm(
        "Install " +
          displayAgent(agent) +
          " on this computer using its official package?",
      )
    )
      return;
    if (
      step === "probe" &&
      !confirm(
        "Send a small test prompt without repository files? This uses your model allowance.",
      )
    )
      return;
    if (
      step === "skill" &&
      !confirm(
        "Install or update the Tokenshare skill for this user? Other agents may share the same skill. Existing edits will be backed up.",
      )
    )
      return;
    setBusy(agent || "loading");
    setNote("");
    try {
      if (step) {
        const result = await call("setup", { agent, step });
        setNote(
          result.message ||
            "Setup updated. Start a new session to pick up changes.",
        );
      }
      setRows(await call("agents"));
    } catch (e) {
      setNote(e.message);
    } finally {
      setBusy("");
    }
  }
  effect(() => {
    void update();
  }, []);
  const sessions = data.sessions.filter((s) => s.agent && s.repo === path);
  async function launchAgent(agent) {
    setBusy(agent);
    try {
      await shell(agent);
      await update();
    } finally {
      setBusy("");
    }
  }
  return (
    <div className="scroll agent-page">
      <div className="agent-inner">
        <div className="row">
          <label>AGENT WORKSPACE</label>
          <i />
          <button onClick={() => open("Prune old worktrees")}>
            <Archive />
            Recovery
          </button>
          <button
            title="Refresh agents"
            disabled={!!busy}
            onClick={() => update()}
          >
            <RefreshCw />
          </button>
        </div>
        <h1>Start a session</h1>
        <div className="row">
          <button
            className="repo-chip"
            onClick={() => open("Repositories")}
            title={path}
          >
            <FolderGit2 />
            {path ? name(path) : "Connect repository"}
            <ChevronDown />
          </button>
          <span className="truncate">
            {path
              ? "Additional agents get their own Git worktrees."
              : "Connect a project to start coding."}
          </span>
        </div>
        {note && <p role="status">{note}</p>}
        {!rows.length && busy && <p>Checking installed agents…</p>}
        <div className="agent-grid">
          {rows.map((a) => (
            <article key={a.agent}>
              <div className="row">
                <div className={"agent-icon " + a.agent}>
                  {
                    { Codex: ">_", OpenCode: "OC", Claude: "✳", Pi: "π" }[
                      a.agent
                    ]
                  }
                </div>
                <div>
                  <strong>{displayAgent(a.agent)}</strong>
                  <div className="session-note" title={a.exe}>
                    {a.exe ? a.version || "Detected" : "Not installed"}
                  </div>
                </div>
              </div>
              <div className="agent-line">
                <span>{a.exe ? a.login : "CLI required"}</span>
                {a.exe && !["Signed in", "Ready"].includes(a.login) && (
                  <button
                    disabled={!!busy}
                    onClick={() => update(a.agent, "login")}
                  >
                    Sign in
                  </button>
                )}
              </div>
              <div className="agent-line" title={a.destination}>
                <span>Skill · {a.skill}</span>
                {a.skill !== "Current" && (
                  <button
                    disabled={!!busy}
                    onClick={() => update(a.agent, "skill")}
                  >
                    {a.skill === "Missing" ? "Install skill" : "Update skill"}
                  </button>
                )}
              </div>
              <div className="row">
                <button
                  className="primary"
                  disabled={!!busy}
                  onClick={() =>
                    !a.exe
                      ? update(a.agent, "install")
                      : path
                        ? launchAgent(a.agent)
                        : open("Repositories")
                  }
                >
                  {busy === a.agent
                    ? "Working…"
                    : !a.exe
                      ? "Install " + displayAgent(a.agent)
                      : path
                        ? "Start session"
                        : "Connect repo"}
                  <ArrowUpRight />
                </button>
                {a.exe && (
                  <button
                    disabled={!!busy}
                    title="Test model access"
                    onClick={() => update(a.agent, "probe")}
                  >
                    Test
                  </button>
                )}
              </div>
            </article>
          ))}
        </div>
        {sessions.length > 0 && (
          <>
            <h3>Project sessions</h3>
            {sessions.map((s) => (
              <button key={s.id} className="option" onClick={() => attach(s)}>
                <em className={s.state} />
                {s.name}
                <span className="truncate">{s.branch}</span>
                {s.review?.iteration && (
                  <small>Review {s.review.iteration}</small>
                )}
                <i />
                {s.review?.stage || s.state}
                <ArrowUpRight />
              </button>
            ))}
          </>
        )}
        <p>
          Use the agent’s own sign-in. Install the skill before asking it to
          queue work or report a completed change.
        </p>
      </div>
    </div>
  );
}
function GitAccounts({
  url = "",
  retry,
}: {
  url?: string;
  retry?: () => Promise<void>;
}) {
  const { path } = use();
  const [data, set] = state<any>(null),
    [busy, wait] = state(""),
    [msg, note] = state(""),
    [identity, edit] = state<any>(null);
  let host = "";
  try {
    const u = new URL(url.trim().replace("https\\://", "https://"));
    if (u.protocol === "https:" && !u.username && !u.password && !u.port)
      host = u.hostname;
  } catch {}
  async function refresh() {
    set(await call("git-accounts"));
  }
  effect(() => {
    void refresh();
    if (path && !retry) call("git-identity", { path }).then(edit);
  }, [path]);
  async function login(p) {
    wait(p.provider);
    note("Finish sign-in in the browser on the controller computer.");
    try {
      await call("git-login", { provider: p.provider });
      await refresh();
      note("Git login saved for " + p.host);
      if (retry && host === p.host) await retry();
    } catch (e) {
      note(e.message);
    } finally {
      wait("");
    }
  }
  return (
    <div className="git-accounts">
      <h3>Git accounts</h3>
      {!data ? (
        <p>Checking sign-in…</p>
      ) : !data.available ? (
        <p>
          For browser sign-in,{" "}
          <a
            href="https://github.com/git-ecosystem/git-credential-manager/blob/main/docs/install.md"
            target="_blank"
            rel="noreferrer"
          >
            install Git Credential Manager
          </a>{" "}
          and reopen this panel.
        </p>
      ) : (
        <>
          {data.providers.map((p) => (
            <div className="agent-line" key={p.host}>
              <strong>{p.provider}</strong>
              <span>{p.connected ? "Login saved" : p.host}</span>
              <button type="button" disabled={!!busy} onClick={() => login(p)}>
                {busy === p.provider
                  ? "Waiting…"
                  : retry && host === p.host
                    ? "Sign in & connect"
                    : p.connected
                      ? "Sign in again"
                      : "Sign in"}
              </button>
            </div>
          ))}
          <p>
            For HTTPS repositories.{" "}
            {data.temporary
              ? "Git keeps credentials in memory for up to eight hours."
              : "Git Credential Manager stores the login."}
          </p>
        </>
      )}
      {identity && (
        <>
          <h3>Commit identity · {name(path)}</h3>
          <p>
            Use your name and a verified or private commit email for this
            repository.
          </p>
          <input
            aria-label="Commit author"
            placeholder="Your name"
            value={identity.name}
            onChange={(e) => edit({ ...identity, name: e.target.value })}
          />
          <input
            type="email"
            aria-label="Commit email"
            placeholder="Commit email"
            value={identity.email}
            onChange={(e) => edit({ ...identity, email: e.target.value })}
          />
          <button
            type="button"
            onClick={async () => {
              edit(await call("git-identity", { path, ...identity }));
              note("Saved for " + name(path));
            }}
          >
            Save identity
          </button>
        </>
      )}
      {msg && <p role="status">{msg}</p>}
    </div>
  );
}

function Worktrees() {
  const { open, attach, refresh } = use();
  const [rows, setRows] = state<any[]>([]),
    [selected, choose] = state<string[]>([]),
    [days, age] = state(0),
    [busy, B] = state(false);
  async function load() {
    const list = await call("worktrees");
    setRows(list);
    choose(list.filter((r) => r.safe).map((r) => r.id));
  }
  effect(() => {
    void load();
  }, []);
  const shown = rows.filter(
    (r) => Date.now() / 1000 - r.updated >= days * 86400,
  );
  async function prune(items, force = false) {
    if (
      !confirm(
        force
          ? "Permanently discard this worktree, its files and branch?\n" +
              items[0].path +
              "\n" +
              items[0].changes +
              "\n" +
              items[0].commits
          : "Remove " +
              items.length +
              " clean, merged worktree(s) and their session branches?",
      )
    )
      return;
    B(true);
    try {
      for (const r of items)
        await call("prune", { id: r.id, preview: r.preview, force });
    } finally {
      B(false);
      await load();
    }
  }
  const safe = shown.filter((r) => r.safe && selected.includes(r.id));
  return (
    <>
      <p>
        Only closed agent worktrees appear here. Original checkouts and running
        sessions are protected.
      </p>
      <select
        aria-label="Worktree age"
        value={days}
        onChange={(e) => age(+e.target.value)}
      >
        {[0, 7, 30, 90].map((n) => (
          <option key={n} value={n}>
            {n ? "Older than " + n + " days" : "All ages"}
          </option>
        ))}
      </select>
      {!shown.length && <p>No archived worktrees in this range.</p>}
      {shown.map((r) => (
        <div className="archive-entry" key={r.id}>
          <div className="row">
            {r.safe && (
              <input
                type="checkbox"
                checked={selected.includes(r.id)}
                onChange={(e) =>
                  choose(
                    e.target.checked
                      ? [...selected, r.id]
                      : selected.filter((x) => x !== r.id),
                  )
                }
              />
            )}
            <strong>
              {name(r.repo)} · {r.agent}
            </strong>
            <i />
            {r.safe ? "Merged" : r.blocked ? "Unavailable" : "Unfinished"}
          </div>
          <p>
            {r.path} · {new Date(r.updated * 1000).toLocaleDateString()}
          </p>
          {r.blocked ? (
            <p>{r.blocked}</p>
          ) : (
            <>
              {(r.changes || r.commits) && (
                <pre>
                  {r.changes}
                  {"\n"}
                  {r.commits}
                </pre>
              )}
              <div className="row">
                <button
                  disabled={busy}
                  onClick={async () => {
                    const s = await call("shell", {
                      shell: r.agent,
                      path: r.repo,
                      recover: r.id,
                    });
                    open("");
                    attach(s);
                    refresh();
                  }}
                >
                  Reopen
                </button>
                <i />
                {!r.safe && (
                  <button
                    className="danger"
                    disabled={busy}
                    onClick={() => prune([r], true)}
                  >
                    Force delete…
                  </button>
                )}
              </div>
            </>
          )}
        </div>
      ))}
      <button
        className="primary"
        disabled={busy || !safe.length}
        onClick={() => prune(safe)}
      >
        Prune selected ({safe.length})
      </button>
    </>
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
  chat: Agents,
  agents: Agents,
};
createRoot(document.getElementById("root")!).render(<App />);
