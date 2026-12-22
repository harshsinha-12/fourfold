export const colors = { rules: "#2f5443", ai: "#35507a", index: "#946a21", luck: "#a4472f" };
export const rupees = v => "₹" + Math.round(v).toLocaleString("en-IN");
export const percent = v => (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(v * 100).toFixed(2) + "%";
export const points = x => (x > 0 ? "+" : x < 0 ? "−" : "") + Math.abs(x * 100).toFixed(1) + " pts";

// What each contender does, matching docs/rules.md and docs/rules-v2.md. [one line, the full story]
export const strategies = {
  rules: ["momentum + crowd cap", "Every month end it ranks stocks by 12 and 6 month momentum, adjusted for volatility. Buys the top 15 above their 200 day average, sells below rank 30. Calmer stocks get more money, and stocks that move together share a 25% cap."],
  ai: ["gpt-6.2-sol, names hidden", "A model sees only numbers for the top 30 and its own holdings, with names and dates hidden. It picks buys and sells inside the same limits as the rules. Five separate runs; the middle one is shown."],
  v1: ["momentum, no crowd cap", "The first version of the rules, without the together cap. Kept as a control: it failed its 2024 to 2026 test."],
  "Momentum 30 fund": ["buy and hold", "Buys a fund tracking the Nifty200 Momentum 30 index and does nothing else. 0.3% yearly fee."],
  "Nifty 200 fund": ["buy and hold the market", "Buys the Nifty 200 total return and does nothing else. 0.3% yearly fee. This is the bar to beat."],
  top30: ["dice, top 30 only", "1,000 portfolios pick at random from the 30 best ranked stocks, trading as often as rules v2. The middle one is shown."],
  all: ["dice, any stock", "1,000 portfolios pick at random from every stock that qualifies, trading as often as rules v2. The middle one is shown."],
};

export const valueOn = (c, day, capital) => c.path.reduce((v, p) => p[0] <= day ? p[1] : v, capital);

export const unique = days => [...new Set(days)].sort();

// Each contender as it stood at the close of a date. Luck is only recorded at month ends.
export function standingsOn(data, day) {
  const latest = day === data.as_of;
  return data.contenders.map(c => {
    let peak = data.capital, fall = 0;
    c.path.filter(p => p[0] <= day).forEach(p => { peak = Math.max(peak, p[1]); fall = Math.max(fall, 1 - p[1] / peak); });
    const value = latest ? c.value : valueOn(c, day, data.capital);
    return { ...c, value, change: value / data.capital - 1,
      fall: latest ? c.fall : c.kind === "luck" ? null : fall, net: latest ? c.net : null };
  }).sort((a, b) => b.value - a.value);
}

// The last recorded day of each month, newest first.
export function monthEnds(data) {
  const last = new Map();
  unique(data.contenders.flatMap(c => c.path.map(p => p[0]))).forEach(d => last.set(d.slice(0, 7), d));
  return [...last.values()].reverse();
}
