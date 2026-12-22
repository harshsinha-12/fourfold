// Reads site.json from the private bucket through /api/data. ?sample shows clearly labelled made-up data.
(() => {
  const colors = {rules: "#2f5443", ai: "#35507a", index: "#946a21", luck: "#a4472f"};
  const rupees = v => "₹" + Math.round(v).toLocaleString("en-IN");
  const percent = v => (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(v * 100).toFixed(2) + "%";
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

  function table(contenders) {
    const scale = contenders.flatMap(c => c.path.map(p => p[1]));
    const head = el("tr", {}, ...["#", "contender", "value", "return", "max drawdown", "path"].map(h => el("th", {}, h)));
    const rows = contenders.map((c, i) => el("tr", {style: `animation-delay:${i * 70}ms`},
      el("td", {}, String(i + 1)), el("td", {class: "name"}, el("i", {style: `background:${colors[c.kind]}`}), c.name),
      el("td", {}, rupees(c.value)), el("td", {class: c.return < 0 ? "down" : "up"}, percent(c.return)),
      el("td", {}, (c.fall * 100).toFixed(1) + "%"), el("td", {}, plot([c], 200, 34, null, scale))));
    return el("div", {class: "scroll"}, el("table", {}, el("thead", {}, head), el("tbody", {}, ...rows)));
  }

  const passMarks = marks => el("ul", {class: "marks"},
    ...marks.map(m => el("li", {class: m.result === "pass" || m.result === "fail" ? m.result : ""}, m.label)));

  function show(data, sample) {
    board.replaceChildren();
    const label = sample ? "SAMPLE DATA, NOT RESULTS · " : data.demo ? "HISTORICAL DEMO · " : "";
    if (data.waiting) {
      stamp.textContent = label + `waiting for the first decision on ${data.first}`;
      board.append(section("Not started yet.",
        el("p", {class: "lede"}, `${rupees(data.capital)} each. First buys on 1 January 2027.`),
        el("a", {class: "button", href: "?sample"}, "preview with sample data")), section("pass marks", passMarks(data.marks)));
      return;
    }
    stamp.textContent = label + `as of ${data.as_of} · month ${data.months} of 36 · ${data.status}`;
    board.append(el("section", {}, table(data.contenders)));
    // The second line of each colour is faded, and the legend matches it.
    const seen = new Set(), lines = data.contenders.filter(c => c.kind !== "luck")
      .map(c => ({...c, faded: seen.has(c.kind) || !seen.add(c.kind)}));
    const chart = plot(lines, 1200, 360, data.band);
    chart.setAttribute("class", "chart");
    const legend = el("p", {class: "legend"}, ...lines.map(c =>
      el("span", {}, el("i", {style: `background:${colors[c.kind]};opacity:${c.faded ? .45 : 1}`}), c.name)));
    board.append(section("wealth path", el("p", {class: "tag"}, "grey band: 5th to 95th percentile of random portfolios"), legend, chart));
    const top = Math.max(...data.holdings.map(h => h.weight), .001);
    const holdings = data.holdings.length ? data.holdings.map(h => el("div", {class: "bar"}, el("span", {}, h.stock),
      el("span", {}, el("u", {style: `width:${h.weight / top * 100}%`})), el("span", {}, (h.weight * 100).toFixed(1) + "%")))
      : [el("p", {class: "tag"}, "no holdings yet")];
    const why = data.actions.length ? data.actions.map(a => el("div", {class: "why"},
      el("b", {class: a.action}, a.action), el("span", {}, a.stock), el("p", {}, a.reason)))
      : [el("p", {class: "tag"}, "no orders at the last decision")];
    board.append(el("section", {class: "two"}, el("div", {}, el("h2", {}, "holdings, rules v2"), ...holdings),
      el("div", {}, el("h2", {}, "why the ai acted"), ...why)));
    board.append(section("pass marks", passMarks(data.marks),
      el("p", {class: "tag"}, `verdict after 36 months · ${Math.max(0, 36 - data.months)} to go`)));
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
