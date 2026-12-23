"use client";
import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { rupees } from "./format";

const when = iso => new Date(iso).toLocaleString("en-IN", { timeZone: "Asia/Kolkata", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", hour12: false });

// Orders are decided at a close and fill at the next open, which shows only once that day's files are in.
function Pending({ data }) {
  const rows = (data.portfolios || []).flatMap(p => p.rows);
  const orders = rows.filter(r => r.status === "to buy" || r.status === "to sell").length;
  if (!orders) return null;
  const untouched = rows.every(r => r.status === "to buy");
  return (
    <p className="pending" role="status">
      <b>{orders} orders pending.</b> Decided at the close on {data.as_of}, they fill at the next trading day's opening price
      and appear after NSE publishes that day's files, usually in the evening.
      {untouched && ` Until then everyone shows ${rupees(data.capital)}.`}
    </p>
  );
}

// The last answer for each source, so coming back to a page shows figures at once while they refresh.
const cache = {};

function Load({ source, sample, title, children }) {
  const [data, setData] = useState(cache[source]);
  const [failed, setFailed] = useState(false);
  const here = usePathname();
  useEffect(() => {
    fetch(source)
      .then(r => { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(fresh => { cache[source] = fresh; setData(fresh); })
      .catch(() => setFailed(true));
  }, [source]);

  const top = stamp => <div className="top"><h1>{title}</h1><p className="tag">{stamp}</p></div>;
  if (!data) {
    if (!failed) return top("loading…");
    return (
      <>
        {top("no published data yet")}
        <section><h2>Nothing to show yet.</h2><p className="lede">The first run publishes here.</p>
          <Link className="button" href={here + "?sample"}>preview with sample data</Link></section>
      </>
    );
  }
  const label = sample ? "SAMPLE DATA, NOT RESULTS · " : data.demo ? "HISTORICAL DEMO · " : "";
  // Two runs a day: 36 hours of silence means something is wrong.
  const stale = !sample && !data.demo && (Date.now() - Date.parse(data.run_at)) / 36e5 > 36;
  return (
    <>
      {top(label + (data.waiting ? `waiting for the first decision on ${data.first}` : `data as of ${data.as_of} close · updated ${when(data.run_at)} IST`))}
      {stale && (
        <p className="stale" role="alert">
          The daily run has not completed since {data.run_at.slice(0, 16).replace("T", " ")} IST. These figures may be old.
        </p>
      )}
      <Pending data={data} />
      {children(data)}
    </>
  );
}

// Reads site.json from the private bucket through /api/data. ?sample shows clearly labelled made-up data.
export default function SiteData({ title, children }) {
  const sample = useSearchParams().has("sample");
  return <Load key={String(sample)} source={sample ? "/sample.json" : "/api/data"} sample={sample} title={title}>{children}</Load>;
}
