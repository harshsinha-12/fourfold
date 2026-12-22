"use client";
import { useMemo, useRef, useState } from "react";
import Plot from "./Plot";
import { colors, monthEnds, percent, points, rupees, standingsOn, strategies, unique, valueOn } from "./format";

const share = x => Math.round(x * 100) + "%";
const dash = (x, f) => x === null ? "-" : f(x);
const Dot = ({ kind, opacity }) => <i style={{ background: colors[kind], opacity }} />;
const Head = ({ cells }) => <thead><tr>{cells.map(h => <th key={h}>{h}</th>)}</tr></thead>;

// Where rules v2 sits among the random portfolios, then and now.
function Luck({ data, day }) {
  const row = data.luck.filter(r => r[0] <= day).pop();
  const x = i => data.luck.length > 1 ? i / (data.luck.length - 1) * 1200 : 1200;
  const y = v => 214 - v * 208;
  return (
    <section>
      <h2>skill, or luck?</h2>
      <div className="stats two-up">
        <div><b>{row ? share(row[1]) : "-"}</b><span>of random top 30 portfolios are behind rules v2</span></div>
        <div><b>{row ? share(row[2]) : "-"}</b><span>of random any-stock portfolios are behind it</span></div>
      </div>
      <p className="tag">after tax, by month end · red: top 30 · blue: any stock · green dashed: the 95% it must reach · grey: a coin toss</p>
      <svg viewBox="0 0 1200 220" preserveAspectRatio="none" className="chart">
        {[[.95, "#2f5443"], [.5, "#dcd7c9"]].map(([level, color]) => (
          <line key={level} x1="0" x2="1200" y1={y(level)} y2={y(level)} stroke={color} strokeDasharray="6 5" vectorEffect="non-scaling-stroke" />
        ))}
        {[[1, "#a4472f"], [2, "#35507a"]].map(([k, color]) => (
          <g key={k} stroke={color}>
            <polyline points={data.luck.map((r, i) => `${x(i)},${y(r[k])}`).join(" ")} fill="none" strokeWidth="1.8" vectorEffect="non-scaling-stroke" />
            {data.luck.map((r, i) => (
              <line key={r[0]} x1={x(i)} x2={x(i) + .01} y1={y(r[k])} y2={y(r[k])} strokeWidth="6" strokeLinecap="round" vectorEffect="non-scaling-stroke" />
            ))}
          </g>
        ))}
      </svg>
    </section>
  );
}

function Runs({ data, day }) {
  const scale = data.runs.flatMap(c => c.path.map(p => p[1]));
  return (
    <section>
      <h2>the five ai runs</h2>
      <p className="tag">same model, same numbers, same rules · the gap between them is the model's own luck</p>
      <div className="scroll"><table>
        <Head cells={["run", "value", "change", "path"]} />
        <tbody>{data.runs.map(c => {
          const value = day === data.as_of ? c.value : valueOn(c, day, data.capital);
          const change = value / data.capital - 1;
          return (
            <tr key={c.name}>
              <td className="name">{c.name}</td><td>{rupees(value)}</td>
              <td className={change < 0 ? "down" : "up"}>{percent(change)}</td>
              <td><Plot series={[{ ...c, path: c.path.filter(p => p[0] <= day) }]} width={200} height={34} scale={scale} /></td>
            </tr>
          );
        })}</tbody>
      </table></div>
    </section>
  );
}

function Risk({ data }) {
  const ready = data.risk.some(r => r.volatility !== null);
  return (
    <section>
      <h2>risk</h2>
      <p className="tag">latest close, before exit tax · beta 1 moves like the Nifty 200 · the range is where the lead could plausibly have landed by chance (90%)</p>
      {ready ? (
        <div className="scroll"><table>
          <Head cells={["contender", "volatility a year", "beta", "lead over Nifty 200", "likely range"]} />
          <tbody>{data.risk.map(r => (
            <tr key={r.name}>
              <td className="name">{r.name}</td>
              <td>{dash(r.volatility, v => (v * 100).toFixed(1) + "%")}</td>
              <td>{dash(r.beta, v => v.toFixed(2))}</td>
              <td>{r.key === "Nifty 200 fund" ? "-" : dash(r.lead, points)}</td>
              <td>{r.key === "Nifty 200 fund" || r.low === null ? "-" : `${points(r.low)} to ${points(r.high)}`}</td>
            </tr>
          ))}</tbody>
        </table></div>
      ) : <p className="lede">Needs about 3 months of daily closes.</p>}
    </section>
  );
}

export default function ByDate({ data }) {
  const [day, setDay] = useState(data.as_of);
  const [picked, setPicked] = useState(false); // rows rise in once, then stay still while dates change
  const heading = useRef(null);
  const select = next => { setDay(next); setPicked(true); };

  const fixed = useMemo(() => {
    const days = unique(data.contenders.flatMap(c => c.path.map(p => p[0])).concat(data.as_of));
    const scale = data.contenders.flatMap(c => c.path.map(p => p[1]));
    // The second line of each colour is faded, and the legend matches it.
    const seen = new Set();
    const lines = data.contenders.filter(c => c.kind !== "luck").map(c => {
      const faded = seen.has(c.kind);
      seen.add(c.kind);
      return { ...c, faded };
    });
    const axis = unique(lines.flatMap(c => c.path.map(p => p[0])).concat(data.band.map(p => p[0])));
    return { days, scale, lines, axis };
  }, [data]);
  const { days, scale, lines, axis } = fixed;

  const at = axis.filter(d => d <= day).length - 1;
  const cursor = Math.max(0, at) / Math.max(1, axis.length - 1) * 1200;
  const pick = event => {
    const box = event.currentTarget.getBoundingClientRect();
    const position = Math.min(1, Math.max(0, (event.clientX - box.left) / box.width));
    select(axis[Math.round(position * (axis.length - 1))]);
  };

  return (
    <>
      <section>
        <p className="tag">where everyone stood on</p>
        <h2 ref={heading}>{day}</h2>
        <input type="range" min="0" max={days.length - 1} value={days.indexOf(day)} aria-label="date"
          onChange={event => select(days[+event.target.value])} />
        <div className="scroll"><table>
          <Head cells={["#", "contender", "value", "change", "worst fall", "after tax if sold", "path"]} />
          <tbody>{standingsOn(data, day).map((c, i) => (
            <tr key={c.name} className={picked ? undefined : "rise"} style={picked ? undefined : { animationDelay: `${i * 70}ms` }}>
              <td>{i + 1}</td>
              <td className="name"><Dot kind={c.kind} />{c.name}<small>{(strategies[c.key] || [""])[0]}</small></td>
              <td>{rupees(c.value)}</td>
              <td className={c.change < 0 ? "down" : "up"}>{percent(c.change)}</td>
              <td>{c.fall === null ? "-" : (c.fall * 100).toFixed(1) + "%"}</td>
              <td>{c.net === null ? "-" : rupees(c.net)}</td>
              <td><Plot series={[{ ...c, path: c.path.filter(p => p[0] <= day) }]} width={200} height={34} scale={scale} /></td>
            </tr>
          ))}</tbody>
        </table></div>
      </section>
      <Luck data={data} day={day} />
      <section>
        <h2>wealth path</h2>
        <p className="tag">hover or tap to pick a date · random portfolios are recorded at month ends · grey band: 5th to 95th percentile of random portfolios</p>
        <p className="legend">{lines.map(c => <span key={c.name}><Dot kind={c.kind} opacity={c.faded ? .45 : 1} />{c.name}</span>)}</p>
        <Plot series={lines} width={1200} height={360} band={data.band} className="chart pick" onPointerMove={pick} onPointerDown={pick}>
          <line x1={cursor} x2={cursor} y1="0" y2="360" stroke="#1f231e" strokeDasharray="3 4" vectorEffect="non-scaling-stroke" />
        </Plot>
      </section>
      <section>
        <h2>month by month</h2>
        <p className="tag">value at each month end · the leader is in bold · pick a date to see it above</p>
        <div className="scroll"><table className="months">
          <Head cells={["month end", ...data.contenders.map(c => c.name)]} />
          <tbody>{monthEnds(data).map(end => {
            const values = data.contenders.map(c => end === data.as_of ? c.value : valueOn(c, end, data.capital));
            const best = Math.max(...values);
            return (
              <tr key={end}>
                <td><button type="button" onClick={() => { select(end); heading.current.scrollIntoView({ behavior: "smooth" }); }}>{end}</button></td>
                {values.map((v, i) => <td key={data.contenders[i].name} className={v === best ? "best" : undefined}>{rupees(v)}</td>)}
              </tr>
            );
          })}</tbody>
        </table></div>
      </section>
      <Runs data={data} day={day} />
      <Risk data={data} />
      <section>
        <h2>who is playing</h2>
        <dl className="who">{data.contenders.flatMap(c => [
          <dt key={c.name}><Dot kind={c.kind} />{c.name}</dt>,
          <dd key={c.name + " story"}>{(strategies[c.key] || ["", ""])[1]}</dd>,
        ])}</dl>
      </section>
    </>
  );
}
