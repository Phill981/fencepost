"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";

interface Light { id: string; label: string; value: string; level: "ok" | "warn" | "bad" | "off"; hint?: string }
interface StatusPayload {
  at: number;
  config: { key: string | null; apiUrl: string; controlUrl: string; mgmtToken: string | null; mode: string; routes: string[] | null; dashboardOrigin: string };
  lights: Light[];
  overall: "ok" | "warn" | "bad";
  latestSeq: number;
  policy: { version: number | null; routes: Array<{ pattern: string; mode: string }> } | null;
}
interface Row {
  seq: number; at: number; requestId: string; path: string; method: string; ua: string | null; ip: string | null;
  family: string | null; verified: boolean | null; score: number | null; verdict: string; source: string; mode: string;
  enforced: boolean; sent: number | null; latencyMs: number; decideLatencyMs: number | null; flagged: boolean;
  charged: boolean | null; challenge: boolean; reason: string | null; ttl: number | null; simulated: string | null;
  decision: unknown;
}
interface Profile { id: string; label: string; blurb: string; expect: string; ip: string; group: string; requests: number; userAgent: string | null }
interface RunSummary { profile: string; ms: number; statuses: Record<string, number>; results: Array<{ path: string; status: number; ms: number; note: string | null; error: string | null }> }

const POLL_MS = 2000;
const GROUPS: Array<[string, string]> = [["identity", "Declared identity"], ["tools", "Tools and headless clients"], ["behaviour", "Behaviour"]];

function shortUa(ua: string | null): string {
  if (!ua) return "—";
  const m = ua.match(/(GPTBot|ClaudeBot|Googlebot|PerplexityBot|Bytespider|python-requests|Scrapy|curl|Go-http-client|Chrome|Firefox|Safari)[^;)\s]*/);
  return m ? m[0] : ua.slice(0, 28);
}
const time = (t: number) => new Date(t).toLocaleTimeString("en-GB", { hour12: false });

export function Console() {
  const [status, setStatus] = useState<StatusPayload | null>(null);
  const [rows, setRows] = useState<Row[]>([]);
  const [profiles, setProfiles] = useState<Profile[]>([]);
  const [runs, setRuns] = useState<Record<string, RunSummary>>({});
  const [running, setRunning] = useState<string | null>(null);
  const [filter, setFilter] = useState("");
  const [selected, setSelected] = useState<number | null>(null);
  const [pollError, setPollError] = useState<string | null>(null);
  const latestSeq = useRef(0);

  const poll = useCallback(async () => {
    try {
      const [s, d] = await Promise.all([
        fetch("/api/testbed/status", { cache: "no-store" }).then((r) => r.json() as Promise<StatusPayload>),
        fetch(`/api/testbed/decisions?since=${latestSeq.current}`, { cache: "no-store" }).then((r) => r.json() as Promise<{ latestSeq: number; rows: Row[] }>),
      ]);
      setStatus(s);
      if (d.rows.length) {
        latestSeq.current = d.latestSeq;
        setRows((prev) => [...d.rows, ...prev].slice(0, 50));
      }
      setPollError(null);
    } catch (err) {
      setPollError(err instanceof Error ? err.message : String(err));
    }
  }, []);

  useEffect(() => {
    fetch("/api/testbed/profiles").then((r) => r.json()).then((p: { profiles: Profile[] }) => setProfiles(p.profiles)).catch(() => {});
    void poll();
    const t = setInterval(() => void poll(), POLL_MS);
    return () => clearInterval(t);
  }, [poll]);

  const simulate = async (id: string) => {
    setRunning(id);
    try {
      const res = await fetch("/api/testbed/simulate", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ profile: id }) });
      const summary = (await res.json()) as RunSummary;
      setRuns((r) => ({ ...r, [id]: summary }));
      await poll();
    } finally {
      setRunning(null);
    }
  };

  const visible = useMemo(() => {
    const q = filter.trim().toLowerCase();
    if (!q) return rows;
    return rows.filter((r) => [r.path, r.ua, r.family, r.verdict, r.source, r.mode, r.simulated, r.ip, r.reason, String(r.sent)].some((v) => v && String(v).toLowerCase().includes(q)));
  }, [rows, filter]);
  const selectedRow = rows.find((r) => r.seq === selected) ?? null;

  return (
    <main className="page">
      <h1>Install console <span className={`pill ${status?.overall ?? "off"}`}>{status ? status.overall : "connecting"}</span></h1>
      <p className="lead">
        This site runs <code>@fencepost/node/next</code> as its middleware. The panel polls the server every 2 s; the buttons make the server send realistic requests to itself; every decision the middleware makes lands in the table.
        {" "}<a href="/troubleshoot">Run the troubleshooting checklist →</a>
      </p>
      {pollError && <p className="note" style={{ color: "var(--bad)" }}>polling failed: {pollError}</p>}

      <div className="grid">
        <section className="panel">
          <h2 style={{ marginTop: 0 }}>Live status</h2>
          <ul className="lights">
            {(status?.lights ?? []).map((l) => (
              <li key={l.id} className="light">
                <span className={`dot ${l.level}`} />
                <span className="label">{l.label}</span>
                <span className="value">
                  <span className="mono">{l.value}</span>
                  {l.hint && l.level !== "ok" && <div className={`hint ${l.level}`}>{l.hint}</div>}
                </span>
              </li>
            ))}
          </ul>
          {status && (
            <p className="note" style={{ marginBottom: 0 }}>
              key {status.config.key ?? "missing"} · decide {status.config.apiUrl} · control {status.config.controlUrl} · configured mode {status.config.mode} · routes {status.config.routes?.join(", ") ?? "all"} · dashboard <a href={status.config.dashboardOrigin} target="_blank" rel="noreferrer">{status.config.dashboardOrigin}</a>
            </p>
          )}
        </section>

        <section className="panel">
          <h2 style={{ marginTop: 0 }}>Simulate a visitor</h2>
          {GROUPS.map(([g, title]) => (
            <div key={g}>
              <div className="group-title">{title}</div>
              <div className="buttons">
                {profiles.filter((p) => p.group === g).map((p) => {
                  const run = runs[p.id];
                  return (
                    <button key={p.id} className="sim" disabled={running !== null} onClick={() => void simulate(p.id)} title={`${p.expect}\n\nUA: ${p.userAgent}\nX-Forwarded-For: ${p.ip}`}>
                      <span className="t">{running === p.id ? "running…" : p.label}</span>
                      <span className="b">{p.blurb}</span>
                      {run && (
                        <span className="r mono">
                          {Object.entries(run.statuses).map(([k, n]) => `${n}×${k}`).join(" ")} in {run.ms} ms
                          {run.results.find((r) => r.note) ? ` · ${run.results.find((r) => r.note)!.note}` : ""}
                        </span>
                      )}
                    </button>
                  );
                })}
              </div>
            </div>
          ))}
          <p className="note">
            <strong>What is real:</strong> the header sets (User-Agent, Accept*, Sec-Fetch-*, crawler-*) are what those clients send. <strong>What is not:</strong> the source address. All requests come from this server; each profile sets <code>X-Forwarded-For</code>, which the SDK believes because the testbed configures <code>trustedProxies</code> to trust every address on purpose (<code>FENCEPOST_TRUSTED_PROXIES</code> overrides it), and the decision API verifies the address it is told. In the sim lab the fixture ranges make &quot;verified GPTBot&quot; reproducible; against production the real operator ranges apply and these addresses are unverified. TLS fingerprints are never seen; the HTTP/2 fingerprint only via the <code>x-h2-fingerprint</code> header. The proxy chain in front of your real site is not tested by any of this.
          </p>
        </section>
      </div>

      <h2>Last 50 decisions</h2>
      <section className="panel">
        <div className="toolbar">
          <input placeholder="filter: path, UA, family, verdict, source, mode, simulated…" value={filter} onChange={(e) => setFilter(e.target.value)} aria-label="Filter decisions" />
          <span className="note">{visible.length} of {rows.length} · newest first · click a row for the full decision</span>
        </div>
        <table className="decisions">
          <thead>
            <tr><th>time</th><th>path</th><th>UA</th><th>family</th><th>ver.</th><th>score</th><th>verdict</th><th>source</th><th>mode</th><th>sent</th><th>ms</th><th>flags</th><th>simulated</th></tr>
          </thead>
          <tbody>
            {visible.map((r) => (
              <tr key={r.seq} className={`row${selected === r.seq ? " selected" : ""}`} onClick={() => setSelected(selected === r.seq ? null : r.seq)}>
                <td className="mono">{time(r.at)}</td>
                <td className="mono path" title={r.path}>{r.method !== "GET" ? `${r.method} ` : ""}{r.path}</td>
                <td className="ua" title={r.ua ?? ""}>{shortUa(r.ua)}</td>
                <td className="mono">{r.family ?? "—"}</td>
                <td>{r.verified === null ? "—" : r.verified ? "yes" : "no"}</td>
                <td className="mono">{r.score ?? "—"}</td>
                <td className={`v-${r.verdict}`}>{r.verdict}</td>
                <td>{r.source}</td>
                <td>{r.mode}</td>
                <td className="mono">{r.sent === null ? "pass" : r.sent}</td>
                <td className="mono">{r.latencyMs}{r.decideLatencyMs !== null ? ` (${r.decideLatencyMs})` : ""}</td>
                <td>{[r.flagged && "flagged", r.charged === true && "charged", r.charged === false && "402", r.challenge && "challenge", r.enforced && "enforced"].filter(Boolean).join(" ") || "—"}</td>
                <td>{r.simulated ?? ""}</td>
              </tr>
            ))}
            {visible.length === 0 && <tr><td colSpan={13} className="note">No decisions yet. Open a page of this site or press a button above.</td></tr>}
          </tbody>
        </table>
        <p className="note">ms = middleware wall time (decide round trip in parentheses). &quot;sent&quot; is the status the SDK answered with; &quot;pass&quot; means the request reached the page. In monitor mode a block is recorded and still passes.</p>
        {selectedRow && (
          <>
            <h2 style={{ marginTop: 12 }}>Decision {selectedRow.requestId}</h2>
            <pre className="json">{JSON.stringify({ ...selectedRow, decision: selectedRow.decision }, null, 2)}</pre>
          </>
        )}
      </section>
    </main>
  );
}
