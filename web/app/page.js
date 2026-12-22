import Link from "next/link";
import CountUp from "../components/CountUp";
import Hero from "../components/Hero";

export default function Home() {
  return (
    <main>
      <section className="hero">
      <div><p className="tag">PAPER MONEY · NSE · T₀ = 23.12.2026</p><h1>Skill, or luck?</h1>
      <p className="lede">Four strategies. ₹2,50,000 each.<br />Real prices, real costs, real tax.</p>
      <Link className="button" href="/standings">see the standings →</Link></div>
      <div><Hero /><small>simulated paths, for illustration only</small></div>
      </section>
      <section className="four">
      <article><span style={{ color: "var(--green)" }}>01</span><h3>rules</h3><p>Momentum, with a cap on crowds.</p></article>
      <article><span style={{ color: "var(--blue)" }}>02</span><h3>ai</h3><p>Five runs of one model. Names hidden.</p></article>
      <article><span style={{ color: "var(--ochre)" }}>03</span><h3>index</h3><p>Buy the market. Hold.</p></article>
      <article><span style={{ color: "var(--rust)" }}>04</span><h3>luck</h3><p>2,000 portfolios picked at random.</p></article></section>
      <section id="rules"><h2>The rules, in a little math.</h2><p className="tag">decided once a month: rank, size, then check for crowds</p>
      <div className="eq"><small>score</small><div className="f"><i>s</i><sub>i</sub> = ½ [ <i>z</i>(<i>r</i><sub>12−1</sub> / σ) + <i>z</i>(<i>r</i><sub>6−1</sub> / σ) ]</div><div><p className="plain">Which stocks have been climbing, smoothly? r is the return over the past 12 (or 6) months, leaving out the latest one, because very recent jumps often snap back. σ is how jumpy the stock is. z compares it with every other stock.</p><p>Buy the top 15 above their 200 day average.</p><p className="example">e.g. up 40% with σ 20% gives 2.0 and beats up 60% with σ 60%, which gives 1.0</p></div></div>
      <div className="eq"><small>size</small><div className="f"><i>w</i><sub>i</sub> ∝ 1 / σ<sub>i</sub> ,&ensp; <i>w</i><sub>i</sub> ≤ 10%</div><div><p className="plain">How much to buy. The share of money w shrinks as jumpiness σ grows, and no stock starts above 10%.</p><p>Calmer stocks get more money.</p><p className="example">e.g. σ of 20% gets twice the money of σ of 40%</p></div></div>
      <div className="eq"><small>crowding</small><div className="f">ρ<sub>ij</sub> ≥ 0.40 &ensp;⇒&ensp; Σ <i>w</i><sub>j</sub> ≤ 25%</div><div><p className="plain">Fifteen stocks can still be one bet. ρ measures how closely two stocks move once the market's own move is removed: 0 is unrelated, 1 is lockstep. From 0.40 up, they count as a group.</p><p>Stocks that move together share one cap.</p><p className="example">e.g. three lenders moving together can hold at most 25% between them</p></div></div>
      <div className="eq"><small>exits</small><div className="f">rank &gt; 30 &ensp;∨&ensp; P &lt; SMA<sub>200</sub></div><div><p className="plain">Sell when a stock drops out of the top 30 or under its own 200 day average.</p><p>No new buys while the Nifty 200 is under its average, or for 4 weeks after a 15% fall from the peak.</p></div></div></section>
      <section><h2>Version 1 failed.</h2><p className="tag">2024 TO 2026, AFTER COSTS AND TAX</p><div className="stats"><div><CountUp color="rust" to={2.7} /><span>version 1, a year</span></div><div><CountUp color="ochre" to={8.8} /><span>Nifty 200 fund</span></div><div><CountUp color="rust" to={36.8} /><span>its worst fall</span></div><div><CountUp color="ochre" to={17.9} /><span>the fund’s worst fall</span></div></div></section>
    </main>
  );
}
