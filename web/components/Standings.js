"use client";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import ByDate from "./ByDate";
import { rupees } from "./format";

// The last answer for each source, so coming back to this page shows figures at once while they refresh.
const cache = {};

const Marks = ({ marks }) => (
  <ul className="marks">
    {marks.map(m => <li key={m.label} className={m.result === "pass" || m.result === "fail" ? m.result : undefined}>{m.label}</li>)}
  </ul>
);
const Sample = () => <Link className="button" href="/standings?sample">preview with sample data</Link>;
const Top = ({ stamp }) => <section><p className="tag">{stamp}</p><h1>Standings</h1></section>;

function Latest({ data }) {
  const top = Math.max(...data.holdings.map(h => h.weight), .001);
  return (
    <>
      <ByDate data={data} />
      <section className="two">
        <div>
          <h2>holdings, rules v2</h2><p className="tag">momentum with the crowd cap, latest close</p>
          {data.holdings.length ? data.holdings.map(h => (
            <div className="bar" key={h.stock}>
              <span>{h.stock}</span><span><u style={{ width: `${h.weight / top * 100}%` }} /></span><span>{(h.weight * 100).toFixed(1)}%</span>
            </div>
          )) : <p className="tag">no holdings yet</p>}
        </div>
        <div>
          <h2>why the ai acted</h2><p className="tag">the middle run's reasons at its last decision</p>
          {/* AI reasons are model output: React renders them as text, never as markup. */}
          {data.actions.length ? data.actions.map((a, i) => (
            <div className="why" key={i}><b className={a.action}>{a.action}</b><span>{a.stock}</span><p>{a.reason}</p></div>
          )) : <p className="tag">no orders at the last decision</p>}
        </div>
      </section>
      <section>
        <h2>pass marks</h2><p className="tag">what rules v2 must do to count as skill · grey: not judged yet</p>
        <Marks marks={data.marks} />
      </section>
    </>
  );
}

// Reads site.json from the private bucket through /api/data. ?sample shows clearly labelled made-up data.
function Board({ sample }) {
  const source = sample ? "/sample.json" : "/api/data";
  const [data, setData] = useState(cache[source]);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    fetch(source)
      .then(r => { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(fresh => { cache[source] = fresh; setData(fresh); })
      .catch(() => setFailed(true));
  }, [source]);

  if (!data) {
    if (!failed) return <Top stamp="loading…" />;
    return (
      <>
        <Top stamp="no published data yet" />
        <section><h2>Nothing to show yet.</h2><p className="lede">The first run publishes the standings here.</p><Sample /></section>
      </>
    );
  }
  const label = sample ? "SAMPLE DATA, NOT RESULTS · " : data.demo ? "HISTORICAL DEMO · " : "";
  // Two runs a day: 36 hours of silence means something is wrong.
  const stale = !sample && !data.demo && (Date.now() - Date.parse(data.run_at)) / 36e5 > 36;
  return (
    <>
      <Top stamp={label + (data.waiting ? `waiting for the first decision on ${data.first}` : `latest close ${data.as_of}`)} />
      {stale && (
        <p className="stale" role="alert">
          The daily run has not completed since {data.run_at.slice(0, 16).replace("T", " ")} IST. These figures may be old.
        </p>
      )}
      {data.waiting ? (
        <>
          <section><h2>Not started yet.</h2><p className="lede">{rupees(data.capital)} each. First buys at the next open after {data.first}.</p><Sample /></section>
          <section><h2>pass marks</h2><Marks marks={data.marks} /></section>
        </>
      ) : <Latest key={data.run_at} data={data} />}
    </>
  );
}

export default function Standings() {
  const sample = useSearchParams().has("sample");
  return <Board key={String(sample)} sample={sample} />;
}
