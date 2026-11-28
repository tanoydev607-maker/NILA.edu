export function MasteryRing({
  value,
  size = 64,
  label,
}: {
  value: number;
  size?: number;
  label?: string;
}) {
  const clamped = Math.max(0, Math.min(1, value));
  const stroke = 5;
  const radius = (size - stroke) / 2;
  const circ = 2 * Math.PI * radius;
  const offset = circ * (1 - clamped);
  const color = clamped >= 0.8 ? '#10a37f' : clamped >= 0.5 ? '#ececec' : '#d97706';

  return (
    <div className="inline-flex flex-col items-center gap-1">
      <div className="relative inline-flex items-center justify-center" style={{ width: size, height: size }}>
        <svg width={size} height={size} className="-rotate-90">
          <circle
            cx={size / 2}
            cy={size / 2}
            r={radius}
            stroke="currentColor"
            strokeWidth={stroke}
            fill="none"
            className="text-black/10 dark:text-white/10"
          />
          <circle
            cx={size / 2}
            cy={size / 2}
            r={radius}
            stroke={color}
            strokeWidth={stroke}
            strokeLinecap="round"
            strokeDasharray={circ}
            strokeDashoffset={offset}
            fill="none"
          />
        </svg>
        <span className="absolute text-xs font-semibold">{Math.round(clamped * 100)}%</span>
      </div>
      {label && <span className="text-xs text-[#5d5d5d] dark:text-[#a1a1a1]">{label}</span>}
    </div>
  );
}
