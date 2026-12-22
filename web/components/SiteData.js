"use client";
import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";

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
      {top(label + (data.waiting ? `waiting for the first decision on ${data.first}` : `latest close ${data.as_of}`))}
      {stale && (
        <p className="stale" role="alert">
          The daily run has not completed since {data.run_at.slice(0, 16).replace("T", " ")} IST. These figures may be old.
        </p>
      )}
      {children(data)}
    </>
  );
}

// Reads site.json from the private bucket through /api/data. ?sample shows clearly labelled made-up data.
export default function SiteData({ title, children }) {
  const sample = useSearchParams().has("sample");
  return <Load key={String(sample)} source={sample ? "/sample.json" : "/api/data"} sample={sample} title={title}>{children}</Load>;
}
