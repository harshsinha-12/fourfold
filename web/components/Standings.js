"use client";
import Link from "next/link";
import ByDate from "./ByDate";
import SiteData from "./SiteData";
import Table from "./Table";
import { rupees } from "./format";

const results = { pass: "pass", fail: "fail" };

const Marks = ({ marks }) => (
  <Table head={["mark", "status"]} className="compact">
    {marks.map(m => (
      <tr key={m.label}><td className="text">{m.label}</td><td className={results[m.result]}>{results[m.result] || "not judged yet"}</td></tr>
    ))}
  </Table>
);

function Latest({ data }) {
  return (
    <>
      <ByDate data={data} />
      <section>
        <h2>why the ai acted</h2>
        <p className="tag">the middle run's reasons at its last decision · <Link href="/portfolios">see every portfolio</Link></p>
        {/* AI reasons are model output: React renders them as text, never as markup. */}
        {data.actions.length ? (
          <Table head={["stock", "action", "reason"]} className="compact">
            {data.actions.map((a, i) => (
              <tr key={i}><td>{a.stock}</td><td><span className={"pill " + a.action}>{a.action}</span></td><td className="text">{a.reason}</td></tr>
            ))}
          </Table>
        ) : <p className="tag">no orders at the last decision</p>}
      </section>
      <section>
        <h2>pass marks</h2><p className="tag">what rules v2 must do to count as skill</p>
        <Marks marks={data.marks} />
      </section>
    </>
  );
}

export default function Standings() {
  return (
    <SiteData title="Standings">
      {data => data.waiting ? (
        <>
          <section><h2>Not started yet.</h2><p className="lede">{rupees(data.capital)} each. First buys at the next open after {data.first}.</p>
            <Link className="button" href="/standings?sample">preview with sample data</Link></section>
          <section><h2>pass marks</h2><Marks marks={data.marks} /></section>
        </>
      ) : <Latest key={data.run_at} data={data} />}
    </SiteData>
  );
}
