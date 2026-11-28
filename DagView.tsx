import { useMemo } from 'react';

export interface DagTopic {
  id: number;
  title: string;
  mastery?: number;
  optional?: boolean;
  prerequisite_ids: number[];
}

export function DagView({
  topics,
  selectedId,
  onSelect,
}: {
  topics: DagTopic[];
  selectedId?: number | null;
  onSelect?: (topicId: number) => void;
}) {
  const layout = useMemo(() => {
    const byId = new Map<number, DagTopic>(topics.map((t) => [t.id, t]));
    const depth = new Map<number, number>();

    function getDepth(id: number, seen = new Set<number>()): number {
      if (depth.has(id)) return depth.get(id)!;
      if (seen.has(id)) return 0;
      seen.add(id);
      const t = byId.get(id);
      if (!t || t.prerequisite_ids.length === 0) {
        depth.set(id, 0);
        return 0;
      }
      const d = 1 + Math.max(...t.prerequisite_ids.map((pid) => getDepth(pid, new Set(seen))));
      depth.set(id, d);
      return d;
    }

    topics.forEach((t) => getDepth(t.id));

    const columns = new Map<number, DagTopic[]>();
    topics.forEach((t) => {
      const d = depth.get(t.id) ?? 0;
      const arr = columns.get(d) || [];
      arr.push(t);
      columns.set(d, arr);
    });

    const colCount = Math.max(1, ...Array.from(columns.keys()).map((k) => k + 1));
    const maxRows = Math.max(1, ...Array.from(columns.values()).map((arr) => arr.length));
    const nodeW = 175;
    const nodeH = 54;
    const gapX = 52;
    const gapY = 22;
    const pad = 20;

    const pos = new Map<number, { x: number; y: number }>();
    for (let c = 0; c < colCount; c++) {
      const arr = columns.get(c) || [];
      arr.forEach((t, r) => {
        pos.set(t.id, {
          x: pad + c * (nodeW + gapX),
          y: pad + r * (nodeH + gapY),
        });
      });
    }

    const width = pad * 2 + colCount * nodeW + Math.max(0, colCount - 1) * gapX;
    const height = pad * 2 + maxRows * nodeH + Math.max(0, maxRows - 1) * gapY;
    return { pos, width, height, nodeW, nodeH };
  }, [topics]);

  if (topics.length === 0) {
    return <div className="text-sm text-[#a1a1a1]">No topics in this course yet.</div>;
  }

  return (
    <div className="overflow-x-auto rounded-xl border border-black/10 bg-[#171717] p-3 dark:border-white/10">
      <svg
        width={layout.width}
        height={layout.height}
        role="img"
        aria-label="Course prerequisite dependency graph"
        className="min-w-full"
      >
        <defs>
          <marker id="nila-arrow" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">
            <path d="M0,0 L8,4 L0,8 Z" fill="#737373" />
          </marker>
        </defs>

        {topics.flatMap((t) =>
          t.prerequisite_ids.map((reqId) => {
            const from = layout.pos.get(reqId);
            const to = layout.pos.get(t.id);
            if (!from || !to) return null;
            const x1 = from.x + layout.nodeW;
            const y1 = from.y + layout.nodeH / 2;
            const x2 = to.x;
            const y2 = to.y + layout.nodeH / 2;
            const mx = (x1 + x2) / 2;
            return (
              <path
                key={`${reqId}-${t.id}`}
                d={`M ${x1} ${y1} C ${mx} ${y1}, ${mx} ${y2}, ${x2} ${y2}`}
                fill="none"
                stroke="#737373"
                strokeWidth="1.5"
                markerEnd="url(#nila-arrow)"
              />
            );
          }),
        )}

        {topics.map((t) => {
          const p = layout.pos.get(t.id)!;
          const m = t.mastery ?? 0;
          const isSel = selectedId === t.id;
          const stroke = isSel ? '#ffffff' : m >= 0.7 ? '#10a37f' : '#404040';
          return (
            <g
              key={t.id}
              transform={`translate(${p.x}, ${p.y})`}
              onClick={() => onSelect?.(t.id)}
              className={onSelect ? 'cursor-pointer' : undefined}
              tabIndex={onSelect ? 0 : undefined}
              role={onSelect ? 'button' : undefined}
              aria-label={`${t.title}, mastery ${Math.round(m * 100)}%`}
              onKeyDown={(e) => {
                if (onSelect && (e.key === 'Enter' || e.key === ' ')) {
                  e.preventDefault();
                  onSelect(t.id);
                }
              }}
            >
              <rect
                width={layout.nodeW}
                height={layout.nodeH}
                rx={10}
                fill="#262626"
                stroke={stroke}
                strokeWidth={isSel ? 2 : 1.25}
              />
              <text x={12} y={23} fill="#ececec" fontSize="12" fontWeight="600">
                {t.title.length > 20 ? `${t.title.slice(0, 19)}…` : t.title}
              </text>
              <text x={12} y={40} fill="#a1a1a1" fontSize="11">
                Mastery: {Math.round(m * 100)}%{t.optional ? ' • Optional' : ''}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}
