// A table that scrolls sideways on narrow screens.
export default function Table({ head, className, children }) {
  return (
    <div className="scroll">
      <table className={className}>
        <thead><tr>{head.map(h => <th key={h}>{h}</th>)}</tr></thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}
