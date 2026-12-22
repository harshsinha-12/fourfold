// Reads site.json from the private bucket through /api/data. ?sample shows clearly labelled made-up data.
(() => {
  const colors = {rules: "#2f5443", ai: "#35507a", index: "#946a21", luck: "#a4472f"};
  const rupees = v => "₹" + Math.round(v).toLocaleString("en-IN");
  const percent = v => (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(v * 100).toFixed(2) + "%";
  // What each contender does, matching docs/rules.md and docs/rules-v2.md. [one line, the full story]
  const strategies = {
    rules: ["momentum + crowd cap", "Every month end it ranks stocks by 12 and 6 month momentum, adjusted for volatility. Buys the top 15 above their 200 day average, sells below rank 30. Calmer stocks get more money, and stocks that move together share a 25% cap."],
    ai: ["gpt-6.2-sol, names hidden", "A model sees only numbers for the top 30 and its own holdings, with names and dates hidden. It picks buys and sells inside the same limits as the rules. Five separate runs; the middle one is shown."],
    v1: ["momentum, no crowd cap", "The first version of the rules, without the together cap. Kept as a control: it failed its 2024 to 2026 test."],
    "Momentum 30 fund": ["buy and hold", "Buys a fund tracking the Nifty200 Momentum 30 index and does nothing else. 0.3% yearly fee."],
    "Nifty 200 fund": ["buy and hold the market", "Buys the Nifty 200 total return and does nothing else. 0.3% yearly fee. This is the bar to beat."],
    top30: ["dice, top 30 only", "1,000 portfolios pick at random from the 30 best ranked stocks, trading as often as rules v2. The middle one is shown."],
    all: ["dice, any stock", "1,000 portfolios pick at random from every stock that qualifies, trading as often as rules v2. The middle one is shown."]
  };
  const board = document.getElementById("board"), stamp = document.getElementById("stamp");
  // Text is always set as text: AI reasons are model output.
  const el = (tag, attrs = {}, ...children) => {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
    node.append(...children);
    return node;
  };
  const svg = (tag, attrs) => {
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
    return node;
  };
  const section = (title, ...children) => el("section", {}, el("h2", {}, title), ...children);

  function plot(series, width, height, band, scale) {
    const days = [...new Set(series.flatMap(s => s.path.map(p => p[0])).concat((band || []).map(p => p[0])))].sort();
    const values = series.flatMap(s => s.path.map(p => p[1])).concat((band || []).flatMap(p => [p[1], p[2]]));
    const low = Math.min(...(scale || values)), high = Math.max(...(scale || values)), span = high - low || 1;
    const x = day => days.indexOf(day) / Math.max(1, days.length - 1) * width;
    const y = v => height - 3 - (v - low) / span * (height - 6);
    const root = svg("svg", {viewBox: `0 0 ${width} ${height}`, preserveAspectRatio: "none"});
    if (band && band.length > 1) {
      const points = band.map(p => `${x(p[0])},${y(p[2])}`).concat([...band].reverse().map(p => `${x(p[0])},${y(p[1])}`));
      root.append(svg("polygon", {points: points.join(" "), fill: "#6f7268", opacity: ".12"}));
    }
    series.forEach(s => root.append(svg("polyline", {
      "stroke-opacity": s.faded ? ".45" : "1",
      points: s.path.map(p => `${x(p[0])},${y(p[1])}`).join(" "), fill: "none", stroke: colors[s.kind],
      "stroke-width": "1.8", "vector-effect": "non-scaling-stroke", pathLength: "1", class: s.path.length > 1 ? "draw" : ""})));
    return root;
  }

  const valueOn = (c, day, capital) => c.path.reduce((v, p) => p[0] <= day ? p[1] : v, capital);

  // Each contender as it stood at the close of a date. Luck is only recorded at month ends.
  function standingsOn(data, day) {
    const latest = day === data.as_of;
    return data.contenders.map(c => {
      let peak = data.capital, fall = 0;
      c.path.filter(p => p[0] <= day).forEach(p => { peak = Math.max(peak, p[1]); fall = Math.max(fall, 1 - p[1] / peak); });
      const value = latest ? c.value : valueOn(c, day, data.capital);
      return {...c, value, change: value / data.capital - 1,
        fall: latest ? c.fall : c.kind === "luck" ? null : fall, net: latest ? c.net : null};
    }).sort((a, b) => b.value - a.value);
  }

  const name = c => el("td", {class: "name"}, el("i", {style: `background:${colors[c.kind]}`}), c.name,
    el("small", {}, (strategies[c.key] || [""])[0]));

  function rows(data, day, scale, animate) {
    return standingsOn(data, day).map((c, i) => el("tr", animate ? {class: "rise", style: `animation-delay:${i * 70}ms`} : {},
      el("td", {}, String(i + 1)), name(c), el("td", {}, rupees(c.value)),
      el("td", {class: c.change < 0 ? "down" : "up"}, percent(c.change)),
      el("td", {}, c.fall === null ? "-" : (c.fall * 100).toFixed(1) + "%"),
      el("td", {}, c.net === null ? "-" : rupees(c.net)),
      el("td", {}, plot([{...c, path: c.path.filter(p => p[0] <= day)}], 200, 34, null, scale))));
  }

  const share = x => Math.round(x * 100) + "%";
  const points = x => (x > 0 ? "+" : x < 0 ? "−" : "") + Math.abs(x * 100).toFixed(1) + " pts";
  const plainTable = (head, rows) => el("div", {class: "scroll"}, el("table", {},
    el("thead", {}, el("tr", {}, ...head.map(h => el("th", {}, h)))), el("tbody", {}, ...rows)));

  // Where rules v2 sits among the random portfolios, then and now.
  function luckView(data) {
    const big = [el("b", {}), el("b", {})];
    const figures = el("div", {class: "stats two-up"},
      el("div", {}, big[0], el("span", {}, "of random top 30 portfolios are behind rules v2")),
      el("div", {}, big[1], el("span", {}, "of random any-stock portfolios are behind it")));
    const chart = svg("svg", {viewBox: "0 0 1200 220", preserveAspectRatio: "none", class: "chart"});
    const x = i => data.luck.length > 1 ? i / (data.luck.length - 1) * 1200 : 1200;
    const y = v => 214 - v * 208;
    [[.95, "#2f5443"], [.5, "#dcd7c9"]].forEach(([level, color]) => chart.append(svg("line",
      {x1: 0, x2: 1200, y1: y(level), y2: y(level), stroke: color, "stroke-dasharray": "6 5", "vector-effect": "non-scaling-stroke"})));
    [1, 2].forEach(k => {
      chart.append(svg("polyline", {points: data.luck.map((row, i) => `${x(i)},${y(row[k])}`).join(" "), fill: "none",
        stroke: k === 1 ? "#a4472f" : "#35507a", "stroke-width": "1.8", "vector-effect": "non-scaling-stroke"}));
      data.luck.forEach((row, i) => chart.append(svg("line", {x1: x(i), x2: x(i) + .01, y1: y(row[k]), y2: y(row[k]),
        stroke: k === 1 ? "#a4472f" : "#35507a", "stroke-width": "6", "stroke-linecap": "round", "vector-effect": "non-scaling-stroke"})));
    });
    const node = section("skill, or luck?", figures,
      el("p", {class: "tag"}, "after tax, by month end · red: top 30 · blue: any stock · green dashed: the 95% it must reach · grey: a coin toss"), chart);
    const update = day => {
      const row = data.luck.filter(r => r[0] <= day).pop();
      big.forEach((b, k) => { b.textContent = row ? share(row[k + 1]) : "-"; });
    };
    return {node, update};
  }

  function runsView(data) {
    const body = el("tbody", {});
    const scale = data.runs.flatMap(c => c.path.map(p => p[1]));
    const update = day => body.replaceChildren(...data.runs.map(c => {
      const value = day === data.as_of ? c.value : valueOn(c, day, data.capital);
      const change = value / data.capital - 1;
      return el("tr", {}, el("td", {class: "name"}, c.name), el("td", {}, rupees(value)),
        el("td", {class: change < 0 ? "down" : "up"}, percent(change)),
        el("td", {}, plot([{...c, path: c.path.filter(p => p[0] <= day)}], 200, 34, null, scale)));
    }));
    const node = section("the five ai runs",
      el("p", {class: "tag"}, "same model, same numbers, same rules · the gap between them is the model's own luck"),
      el("div", {class: "scroll"}, el("table", {},
        el("thead", {}, el("tr", {}, ...["run", "value", "change", "path"].map(h => el("th", {}, h)))), body)));
    return {node, update};
  }

  function riskView(data) {
    const dash = (x, f) => x === null ? "-" : f(x);
    const ready = data.risk.some(r => r.volatility !== null);
    return section("risk",
      el("p", {class: "tag"}, "latest close, before exit tax · beta 1 moves like the Nifty 200 · the range is where the lead could plausibly have landed by chance (90%)"),
      ready ? plainTable(["contender", "volatility a year", "beta", "lead over Nifty 200", "likely range"],
        data.risk.map(r => el("tr", {}, el("td", {class: "name"}, r.name),
          el("td", {}, dash(r.volatility, v => (v * 100).toFixed(1) + "%")), el("td", {}, dash(r.beta, v => v.toFixed(2))),
          el("td", {}, r.key === "Nifty 200 fund" ? "-" : dash(r.lead, points)),
          el("td", {}, r.key === "Nifty 200 fund" || r.low === null ? "-" : `${points(r.low)} to ${points(r.high)}`))))
        : el("p", {class: "lede"}, "Needs about 3 months of daily closes."));
  }

  // The last recorded day of each month, newest first.
  function monthEnds(data) {
    const last = new Map();
    [...new Set(data.contenders.flatMap(c => c.path.map(p => p[0])))].sort().forEach(d => last.set(d.slice(0, 7), d));
    return [...last.values()].reverse();
  }

  function byDate(data) {
    const days = [...new Set(data.contenders.flatMap(c => c.path.map(p => p[0])).concat(data.as_of))].sort();
    const scale = data.contenders.flatMap(c => c.path.map(p => p[1]));
    const body = el("tbody", {}, ...rows(data, data.as_of, scale, true));
    const heading = el("h2", {}, data.as_of);
    const slider = el("input", {type: "range", min: "0", max: String(days.length - 1), value: String(days.length - 1),
      "aria-label": "date"});

    // The second line of each colour is faded, and the legend matches it.
    const seen = new Set(), lines = data.contenders.filter(c => c.kind !== "luck")
      .map(c => ({...c, faded: seen.has(c.kind) || !seen.add(c.kind)}));
    const chart = plot(lines, 1200, 360, data.band);
    chart.setAttribute("class", "chart pick");
    const axis = [...new Set(lines.flatMap(c => c.path.map(p => p[0])).concat(data.band.map(p => p[0])))].sort();
    const cursor = svg("line", {y1: 0, y2: 360, stroke: "#1f231e", "stroke-dasharray": "3 4", "vector-effect": "non-scaling-stroke"});
    chart.append(cursor);
    const legend = el("p", {class: "legend"}, ...lines.map(c =>
      el("span", {}, el("i", {style: `background:${colors[c.kind]};opacity:${c.faded ? .45 : 1}`}), c.name)));

    const luck = luckView(data), runs = runsView(data);
    const select = day => {
      luck.update(day);
      runs.update(day);
      heading.textContent = day;
      slider.value = String(days.indexOf(day));
      body.replaceChildren(...rows(data, day, scale, false));
      const at = axis.filter(d => d <= day).length - 1;
      const x = Math.max(0, at) / Math.max(1, axis.length - 1) * 1200;
      cursor.setAttribute("x1", x);
      cursor.setAttribute("x2", x);
    };
    slider.addEventListener("input", () => select(days[+slider.value]));
    const pick = event => {
      const box = chart.getBoundingClientRect();
      const share = Math.min(1, Math.max(0, (event.clientX - box.left) / box.width));
      select(axis[Math.round(share * (axis.length - 1))]);
    };
    chart.addEventListener("pointermove", pick);
    chart.addEventListener("pointerdown", pick);
    select(data.as_of);
    body.replaceChildren(...rows(data, data.as_of, scale, true));

    const head = el("tr", {}, ...["#", "contender", "value", "change", "worst fall", "after tax if sold", "path"].map(h => el("th", {}, h)));
    const columns = data.contenders;
    const history = el("table", {class: "months"},
      el("thead", {}, el("tr", {}, el("th", {}, "month end"), ...columns.map(c => el("th", {}, c.name)))),
      el("tbody", {}, ...monthEnds(data).map(day => {
        const values = columns.map(c => day === data.as_of ? c.value : valueOn(c, day, data.capital));
        const best = Math.max(...values);
        const date = el("button", {type: "button"}, day);
        date.addEventListener("click", () => { select(day); heading.scrollIntoView({behavior: "smooth"}); });
        return el("tr", {}, el("td", {}, date), ...values.map(v => el("td", v === best ? {class: "best"} : {}, rupees(v))));
      })));

    return [
      el("section", {}, el("p", {class: "tag"}, "where everyone stood on"), heading, slider,
        el("div", {class: "scroll"}, el("table", {}, el("thead", {}, head), body))),
      luck.node,
      section("wealth path", el("p", {class: "tag"}, "hover or tap to pick a date · random portfolios are recorded at month ends · grey band: 5th to 95th percentile of random portfolios"), legend, chart),
      section("month by month", el("p", {class: "tag"}, "value at each month end · the leader is in bold · pick a date to see it above"),
        el("div", {class: "scroll"}, history)),
      runs.node,
      riskView(data),
      section("who is playing", el("dl", {class: "who"}, ...data.contenders.flatMap(c => [
        el("dt", {}, el("i", {style: `background:${colors[c.kind]}`}), c.name),
        el("dd", {}, (strategies[c.key] || ["", ""])[1])])))
    ];
  }

  const passMarks = marks => el("ul", {class: "marks"},
    ...marks.map(m => el("li", {class: m.result === "pass" || m.result === "fail" ? m.result : ""}, m.label)));

  function show(data, sample) {
    board.replaceChildren();
    const label = sample ? "SAMPLE DATA, NOT RESULTS · " : data.demo ? "HISTORICAL DEMO · " : "";
    // Two runs a day: 36 hours of silence means something is wrong.
    const hours = (Date.now() - Date.parse(data.run_at)) / 36e5;
    if (!sample && !data.demo && hours > 36) {
      board.append(el("p", {class: "stale", role: "alert"},
        `The daily run has not completed since ${data.run_at.slice(0, 16).replace("T", " ")} IST. These figures may be old.`));
    }
    if (data.waiting) {
      stamp.textContent = label + `waiting for the first decision on ${data.first}`;
      board.append(section("Not started yet.",
        el("p", {class: "lede"}, `${rupees(data.capital)} each. First buys on 1 January 2027.`),
        el("a", {class: "button", href: "?sample"}, "preview with sample data")), section("pass marks", passMarks(data.marks)));
      return;
    }
    stamp.textContent = label + `latest close ${data.as_of}`;
    board.append(...byDate(data));
    const top = Math.max(...data.holdings.map(h => h.weight), .001);
    const holdings = data.holdings.length ? data.holdings.map(h => el("div", {class: "bar"}, el("span", {}, h.stock),
      el("span", {}, el("u", {style: `width:${h.weight / top * 100}%`})), el("span", {}, (h.weight * 100).toFixed(1) + "%")))
      : [el("p", {class: "tag"}, "no holdings yet")];
    const why = data.actions.length ? data.actions.map(a => el("div", {class: "why"},
      el("b", {class: a.action}, a.action), el("span", {}, a.stock), el("p", {}, a.reason)))
      : [el("p", {class: "tag"}, "no orders at the last decision")];
    board.append(el("section", {class: "two"},
      el("div", {}, el("h2", {}, "holdings, rules v2"), el("p", {class: "tag"}, "momentum with the crowd cap, latest close"), ...holdings),
      el("div", {}, el("h2", {}, "why the ai acted"), el("p", {class: "tag"}, "the middle run's reasons at its last decision"), ...why)));
    board.append(section("pass marks", el("p", {class: "tag"}, "what rules v2 must do to count as skill · grey: not judged yet"),
      passMarks(data.marks)));
  }

  const sample = new URLSearchParams(location.search).has("sample");
  fetch(sample ? "sample.json" : "/api/data")
    .then(r => { if (!r.ok) throw new Error(r.status); return r.json(); })
    .then(data => show(data, sample))
    .catch(() => {
      stamp.textContent = "no published data yet";
      board.replaceChildren(section("Nothing to show yet.",
        el("p", {class: "lede"}, "The first run publishes the standings here."),
        el("a", {class: "button", href: "?sample"}, "preview with sample data")));
    });
})();
