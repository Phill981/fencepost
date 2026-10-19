"use client";

import { useEffect, useState } from "react";

interface CheckDef { id: string; title: string; about: string; slow: boolean }
interface CheckResult { id: string; status: "pass" | "fail" | "warn" | "skip"; detail: string; fix?: string; ms: number }

const LEVEL: Record<CheckResult["status"], string> = { pass: "ok", fail: "bad", warn: "warn", skip: "off" };

export function Troubleshoot() {
  const [checks, setChecks] = useState<CheckDef[]>([]);
  const [results, setResults] = useState<Record<string, CheckResult | "running">>({});
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    fetch("/api/testbed/checks").then((r) => r.json()).then((p: { checks: CheckDef[] }) => setChecks(p.checks)).catch(() => {});
  }, []);

  const runOne = async (id: string) => {
    setResults((r) => ({ ...r, [id]: "running" }));
    try {
      const res = await fetch(`/api/testbed/checks/${id}`, { method: "POST" });
      const result = (await res.json()) as CheckResult;
      setResults((r) => ({ ...r, [id]: result }));
    } catch (err) {
      setResults((r) => ({ ...r, [id]: { id, status: "fail", detail: `request failed: ${err instanceof Error ? err.message : String(err)}`, ms: 0 } }));
    }
  };

  const runAll = async () => {
    setBusy(true);
    setResults({});
    for (const c of checks) await runOne(c.id);
    setBusy(false);
  };

  const done = Object.values(results).filter((r) => r !== "running") as CheckResult[];
  const summary = done.length ? `${done.filter((r) => r.status === "pass").length} pass · ${done.filter((r) => r.status === "fail").length} fail · ${done.filter((r) => r.status === "warn").length} warn · ${done.filter((r) => r.status === "skip").length} skipped` : null;

  return (
    <main className="page">
      <h1>Troubleshooting checklist</h1>
      <p className="lead">Each check runs on this server, in order, and names the fix when it fails. The event round trip takes up to 75 s. {summary && <span className="pill">{summary}</span>}</p>
      <p>
        <button className="primary" disabled={busy || checks.length === 0} onClick={() => void runAll()}>{busy ? "Running…" : "Run all checks"}</button>
      </p>
      <section className="panel">
        <ul className="checks">
          {checks.map((c) => {
            const r = results[c.id];
            const level = r === undefined ? "off" : r === "running" ? "warn" : LEVEL[r.status];
            return (
              <li key={c.id} className="check">
                <span className={`dot ${level}`} />
                <div>
                  <div className="title">
                    {c.title}{" "}
                    <span className="pill">{r === undefined ? "not run" : r === "running" ? "running…" : `${r.status} · ${r.ms} ms`}</span>{" "}
                    <button className="sim" style={{ padding: "0 8px" }} disabled={busy || r === "running"} onClick={() => void runOne(c.id)}>run</button>
                  </div>
                  <div className="about">{c.about}</div>
                  {r !== undefined && r !== "running" && <div className="detail mono">{r.detail}</div>}
                  {r !== undefined && r !== "running" && r.fix && <div className={`fix ${r.status === "fail" ? "bad" : ""}`}><strong>Fix:</strong> {r.fix}</div>}
                </div>
              </li>
            );
          })}
        </ul>
      </section>
    </main>
  );
}
