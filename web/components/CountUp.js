"use client";
import { useEffect, useRef } from "react";

// Counts a figure up the first time it scrolls into view.
export default function CountUp({ to, color }) {
  const ref = useRef(null);
  useEffect(() => {
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    let frame;
    const seen = new IntersectionObserver(([{ isIntersecting, target }]) => {
      if (!isIntersecting) return;
      seen.disconnect();
      const begin = performance.now();
      const tick = now => {
        const p = Math.min(1, Math.max(0, (now - begin) / 1200));
        target.textContent = (to * p).toFixed(1) + "%";
        if (p < 1) frame = requestAnimationFrame(tick);
      };
      frame = requestAnimationFrame(tick);
    }, { threshold: .6 });
    seen.observe(ref.current);
    return () => { seen.disconnect(); cancelAnimationFrame(frame); };
  }, [to]);
  return <b ref={ref} style={{ color: `var(--${color})` }}>{to + "%"}</b>;
}
