"use client";
import { useState } from "react";
import SiteData from "./SiteData";
import Table from "./Table";
import { colors, rupees } from "./format";

const share = w => (w * 100).toFixed(1) + "%";

// Every stock anyone owns or has ordered, against every portfolio: agreement and disagreement at a glance.
function Matrix({ portfolios }) {
  const stocks = new Map();
  portfolios.forEach((p, i) => p.rows.forEach(r => {
    if (!stocks.has(r.stock)) stocks.set(r.stock, []);
    stocks.get(r.stock)[i] = r;
  }));
  const holders = cells => cells.filter(Boolean).length;
  const total = cells => cells.reduce((sum, r) => sum + (r ? r.weight : 0), 0);
  const rows = [...stocks].sort((a, b) => holders(b[1]) - holders(a[1]) || total(b[1]) - total(a[1]) || a[0].localeCompare(b[0]));
  return (
    <section>
      <h2>who holds what</h2>
      <p className="tag">share of each portfolio · darker is bigger · dashed: ordered, fills at the next open · struck through: being sold</p>
      {rows.length ? (
        <Table head={["stock", ...portfolios.map(p => p.name), "held by"]} className="matrix">
          {rows.map(([stock, cells]) => (
            <tr key={stock}>
              <th scope="row">{stock}</th>
              {portfolios.map((p, i) => {
                const r = cells[i];
                return (
                  <td key={p.name} className={r ? r.status.replace(" ", "-") : "none"}
                    style={r ? { "--fill": `${Math.round(8 + Math.min(r.weight, .1) * 320)}%`, "--tone": colors[p.kind] } : undefined}>
                    {r ? share(r.weight) : "·"}
                  </td>
                );
              })}
              <td>{holders(cells)} of {portfolios.length}</td>
            </tr>
          ))}
        </Table>
      ) : <p className="tag">no stocks yet</p>}
    </section>
  );
}

function One({ portfolios }) {
  const [name, setName] = useState(portfolios[0].name);
  const p = portfolios.find(x => x.name === name) || portfolios[0];
  const held = p.rows.filter(r => r.status !== "to buy").length;
  const ordered = p.rows.length - held;
  return (
    <section>
      <h2>one portfolio at a time</h2>
      <div className="choices" role="group" aria-label="portfolio">
        {portfolios.map(x => (
          <button key={x.name} type="button" aria-pressed={x.name === p.name} onClick={() => setName(x.name)}>
            <i style={{ background: colors[x.kind] }} />{x.name}
          </button>
        ))}
      </div>
      <dl className="facts">
        <div><dt>value</dt><dd>{rupees(p.value)}</dd></div>
        <div><dt>cash</dt><dd>{share(Math.max(0, p.cash))}</dd></div>
        <div><dt>stocks held</dt><dd>{held}</dd></div>
        <div><dt>ordered</dt><dd>{ordered}</dd></div>
      </dl>
      {p.middle && <p className="tag">this is the middle run, the one shown as "ai, median of 5"</p>}
      {p.rows.length ? (
        <Table head={["stock", "status", "weight", "shares", "value", "reason"]} className="compact">
          {p.rows.map(r => (
            <tr key={r.stock + r.status}>
              <td>{r.stock}</td>
              <td><span className={"pill " + r.status.replace(" ", "-")}>{r.status}</span></td>
              <td>{share(r.weight)}</td>
              <td>{r.shares ?? "-"}</td>
              <td>{rupees(r.value)}</td>
              <td className="text">{r.reason || "-"}</td>
            </tr>
          ))}
        </Table>
      ) : <p className="tag">all in cash</p>}
    </section>
  );
}

export default function Portfolios() {
  return (
    <SiteData title="Portfolios">
      {data => data.portfolios?.length ? (
        <>
          <Matrix portfolios={data.portfolios} />
          <One portfolios={data.portfolios} />
          <section>
            <h2>the others</h2>
            <Table head={["contender", "what it owns"]} className="compact">
              <tr><td>nifty 200 fund</td><td className="text">One index fund, bought at the first fill and held.</td></tr>
              <tr><td>momentum 30 fund</td><td className="text">One index fund, bought at the first fill and held.</td></tr>
              <tr><td>random, top 30 and any stock</td><td className="text">1,000 different portfolios each, so there is no single list. Their middle value is on the standings.</td></tr>
            </Table>
          </section>
        </>
      ) : <section><h2>Not published yet.</h2><p className="lede">Portfolios appear after the next daily run.</p></section>}
    </SiteData>
  );
}
