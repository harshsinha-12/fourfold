import { colors, unique } from "./format";

export default function Plot({ series, width, height, band, scale, children, ...props }) {
  const days = unique(series.flatMap(s => s.path.map(p => p[0])).concat((band || []).map(p => p[0])));
  const values = series.flatMap(s => s.path.map(p => p[1])).concat((band || []).flatMap(p => [p[1], p[2]]));
  const low = Math.min(...(scale || values)), high = Math.max(...(scale || values)), span = high - low || 1;
  const x = day => days.indexOf(day) / Math.max(1, days.length - 1) * width;
  const y = v => height - 3 - (v - low) / span * (height - 6);
  return (
    <svg viewBox={`0 0 ${width} ${height}`} preserveAspectRatio="none" {...props}>
      {band && band.length > 1 && (
        <polygon fill="#6f7268" opacity=".12"
          points={band.map(p => `${x(p[0])},${y(p[2])}`).concat([...band].reverse().map(p => `${x(p[0])},${y(p[1])}`)).join(" ")} />
      )}
      {series.map(s => (
        <polyline key={s.name} points={s.path.map(p => `${x(p[0])},${y(p[1])}`).join(" ")} fill="none" stroke={colors[s.kind]}
          strokeOpacity={s.faded ? ".45" : "1"} strokeWidth="1.8" vectorEffect="non-scaling-stroke" pathLength="1"
          className={s.path.length > 1 ? "draw" : undefined} />
      ))}
      {children}
    </svg>
  );
}
