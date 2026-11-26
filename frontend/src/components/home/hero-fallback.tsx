const CARDS = [
  { x: 40, y: 50, r: -8 },
  { x: 400, y: 30, r: 6 },
  { x: 440, y: 250, r: -5 },
  { x: 30, y: 260, r: 7 },
  { x: 230, y: 320, r: -3 },
];

function hexPoints(cx: number, cy: number, r: number): string {
  return Array.from({ length: 6 }, (_, i) => {
    const angle = (Math.PI / 3) * i - Math.PI / 2;
    return `${cx + r * Math.cos(angle)},${cy + r * Math.sin(angle)}`;
  }).join(" ");
}

export function HeroFallback({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 600 420" className={className} aria-hidden="true">
      {CARDS.map((card) => (
        <line
          key={`line-${card.x}`}
          x1={300}
          y1={200}
          x2={card.x + 65}
          y2={card.y + 40}
          className="stroke-border"
          strokeWidth={1.5}
        />
      ))}
      {CARDS.map((card) => (
        <g key={`card-${card.x}`} transform={`rotate(${card.r} ${card.x + 65} ${card.y + 40})`}>
          <rect x={card.x} y={card.y} width={130} height={80} rx={14} className="fill-card stroke-border" strokeWidth={1.5} />
          <rect x={card.x + 16} y={card.y + 18} width={26} height={26} rx={7} className="fill-brand/30" />
          <rect x={card.x + 16} y={card.y + 54} width={80} height={8} rx={4} className="fill-border" />
        </g>
      ))}
      <circle cx={300} cy={200} r={74} fill="none" className="stroke-brand/40" strokeDasharray="4 6" />
      <polygon points={hexPoints(300, 200, 46)} className="fill-brand" />
    </svg>
  );
}