// A fan of random walks with four contenders racing across it. Illustrative, not results.
(() => {
  const canvas = document.getElementById("paths"), ctx = canvas.getContext("2d");
  const steps = 120, still = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const lines = [["rules", "#2f5443"], ["ai", "#35507a"], ["index", "#946a21"], ["luck", "#a4472f"]];
  // Who wins is shuffled every round: the animation must not suggest a result.
  const drifts = () => [.55, .4, .2, 0].map(d => [Math.random(), d]).sort().map(p => p[1]);
  const gauss = () => Math.sqrt(-2 * Math.log(1 - Math.random())) * Math.cos(2 * Math.PI * Math.random());
  const walk = (drift, vol) => { let y = 0; return Array.from({length: steps}, (_, i) => i ? (y += drift + gauss() * vol) : 0); };
  let cloud, race, start;
  const reset = () => { cloud = Array.from({length: 140}, () => walk(0, 1.3)); race = drifts().map(d => walk(d, 1)); start = performance.now(); };

  function frame(now) {
    const w = canvas.clientWidth, h = canvas.clientHeight, ratio = devicePixelRatio || 1;
    if (canvas.width !== Math.round(w * ratio)) { canvas.width = Math.round(w * ratio); canvas.height = Math.round(h * ratio); }
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    ctx.clearRect(0, 0, w, h);
    const progress = still ? 1 : Math.min(1, (now - start) / 7000), n = Math.max(2, Math.floor(progress * steps));
    const all = [...race, ...cloud].flat(), reach = Math.max(...all.map(Math.abs)) || 1;
    const x = i => i / (steps - 1) * (w - 60), y = v => h / 2 - v / reach * (h / 2 - 14);
    const draw = (path, color, width, alpha) => {
      ctx.globalAlpha = alpha; ctx.strokeStyle = color; ctx.lineWidth = width; ctx.beginPath();
      for (let i = 0; i < n; i++) ctx[i ? "lineTo" : "moveTo"](x(i), y(path[i]));
      ctx.stroke();
    };
    cloud.forEach(path => draw(path, "#6f7268", 1, .13));
    race.forEach((path, k) => draw(path, lines[k][1], 2.2, 1));
    // Labels at the leading edge, nudged apart so they never overlap.
    let last = -20;
    ctx.font = '12px "IBM Plex Mono", monospace';
    race.map((path, k) => [y(path[n - 1]), k]).sort((a, b) => a[0] - b[0]).forEach(([at, k]) => {
      last = Math.max(at, last + 14); ctx.fillStyle = lines[k][1]; ctx.fillText(lines[k][0], x(n - 1) + 8, last + 4);
    });
    ctx.globalAlpha = 1;
    if (!still && now - start > 10000) reset();
    if (!still) requestAnimationFrame(frame);
  }
  reset();
  requestAnimationFrame(frame);
  if (still) addEventListener("resize", () => requestAnimationFrame(frame));

  // Count the version 1 numbers up when they scroll into view.
  const counter = new IntersectionObserver(entries => entries.forEach(({isIntersecting, target}) => {
    if (!isIntersecting) return;
    counter.unobserve(target);
    const to = +target.dataset.to, begin = performance.now();
    const tick = now => {
      const p = Math.min(1, (now - begin) / 1200);
      target.textContent = (to * p).toFixed(1) + "%";
      if (p < 1) requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  }), {threshold: .6});
  if (!still) document.querySelectorAll("[data-to]").forEach(el => counter.observe(el));
})();
