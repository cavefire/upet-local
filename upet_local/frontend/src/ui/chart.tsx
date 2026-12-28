// A small chart with one series, a readout on hover, and keyboard access.
import { type KeyboardEvent, type PointerEvent, useLayoutEffect, useRef, useState } from 'react';

export interface Point { label: string; value: number | null }
interface ChartProps {
  points: Point[];
  type: 'line' | 'bar';
  color: string;
  name: string;
  unit: 'days' | 'months';
  format: (value: number) => string;
  whole?: boolean; // only whole numbers on the axis
}

const H = 200, LEFT = 40, RIGHT = 14, TOP = 12, BOTTOM = 26;

export function ticks(min: number, max: number, count = 4): number[] {
  const raw = (max - min) / count || 1, magnitude = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * magnitude).find((s) => s >= raw)!;
  const out: number[] = [];
  for (let v = Math.floor(min / step) * step; ; v += step) {
    out.push(+v.toFixed(6));
    if (v >= max - 1e-9) return out;
  }
}

function axis(values: number[], fromZero: boolean, whole?: boolean): number[] {
  const high = Math.max(...values), low = Math.min(...values), pad = Math.max((high - low) * 0.25, high * 0.03);
  const marks = fromZero ? ticks(0, high || 1) : ticks(Math.max(0, low - pad), high + pad);
  return whole ? [...new Set(marks.map(Math.ceil))] : marks;
}

export function Chart({ points, type, color, name, unit, format, whole }: ChartProps) {
  const host = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0), [shown, setShown] = useState<number | null>(null);
  useLayoutEffect(() => {
    const observer = new ResizeObserver(([entry]) => setWidth(entry!.contentRect.width));
    observer.observe(host.current!);
    return () => observer.disconnect();
  }, []);

  const known = points.flatMap((p, i) => (p.value == null ? [] : [{ label: p.label, value: p.value, i }]));
  if (!known.length) return <div ref={host}><p className="text-muted">Nothing recorded in this period.</p></div>;

  const W = Math.max(width, 240), values = known.map((p) => p.value), marks = axis(values, type === 'bar', whole);
  const low = marks[0]!, high = marks.at(-1)!, step = (W - LEFT - RIGHT) / points.length;
  const x = (i: number) => LEFT + step * (i + 0.5), y = (v: number) => TOP + (H - TOP - BOTTOM) * (1 - (v - low) / (high - low));
  const every = Math.max(1, Math.ceil(points.length / Math.max(2, Math.floor((W - LEFT) / 80))));
  const now = shown === null ? undefined : known[Math.min(shown, known.length - 1)];

  const point = (e: PointerEvent<SVGSVGElement>) => {
    const at = (e.clientX - e.currentTarget.getBoundingClientRect().left - LEFT) / step - 0.5;
    setShown(known.reduce((best, p, n) => (Math.abs(p.i - at) < Math.abs(known[best]!.i - at) ? n : best), 0));
  };
  const move = (e: KeyboardEvent) => {
    const by = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
    if (!by) return;
    e.preventDefault();
    setShown((n) => Math.max(0, Math.min(known.length - 1, (n ?? known.length - 1) + by)));
  };

  return (
    <div ref={host} className="relative touch-pan-y">
      <svg viewBox={`0 0 ${W} ${H}`} height={H} role="img" tabIndex={0} className="block w-full overflow-visible tabular-nums"
        aria-label={`${name}. ${known.length} ${unit}, from ${format(Math.min(...values))} to ${format(Math.max(...values))}. Use the arrow keys to read single ${unit}.`}
        onPointerMove={point} onPointerLeave={() => setShown(null)} onFocus={() => setShown(known.length - 1)} onBlur={() => setShown(null)} onKeyDown={move}>
        <g fontSize="12" fill="var(--muted)">
          {marks.map((m) => (
            <g key={m}>
              <line x1={LEFT} x2={W - RIGHT} y1={y(m)} y2={y(m)} stroke="var(--line)" />
              <text x={LEFT - 8} y={y(m) + 4} textAnchor="end">{m}</text>
            </g>
          ))}
          {points.map((p, i) => (points.length - 1 - i) % every === 0 && (
            <text key={i} x={x(i)} y={H - 6} textAnchor={i === points.length - 1 && points.length > 8 ? 'end' : 'middle'}>{p.label}</text>
          ))}
        </g>
        {type === 'bar' ? known.map((p) => p.value > 0 && <Bar key={p.i} x={x(p.i)} top={y(p.value)} bottom={y(low)} width={Math.min(24, Math.max(2, step - 2))} color={color} />) : (
          <>
            <path d={known.map((p, n) => `${n ? 'L' : 'M'}${x(p.i)} ${y(p.value)}`).join('')} fill="none" stroke={color} strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" />
            {known.length < 3 && known.map((p) => <circle key={p.i} cx={x(p.i)} cy={y(p.value)} r="4" fill={color} />)}
            {now && <line x1={x(now.i)} x2={x(now.i)} y1={TOP} y2={H - BOTTOM} stroke="var(--muted)" />}
            {now && <circle cx={x(now.i)} cy={y(now.value)} r="5" fill={color} stroke="var(--surface)" strokeWidth="2" />}
          </>
        )}
      </svg>
      <div aria-live="polite">
        {now && (
          <p className="pointer-events-none absolute top-0 -translate-x-1/2 rounded-lg border border-line bg-surface px-2.5 py-1.5 text-sm whitespace-nowrap shadow-lg"
            style={{ left: Math.max(55, Math.min(W - 55, x(now.i))) }}>
            <b className="block text-base">{format(now.value)}</b>{now.label}
          </p>
        )}
      </div>
    </div>
  );
}

function Bar({ x, top, bottom, width, color }: { x: number; top: number; bottom: number; width: number; color: string }) {
  const r = Math.min(4, width / 2, bottom - top);
  return <path fill={color} d={`M${x - width / 2} ${bottom}V${top + r}q0 ${-r} ${r} ${-r}h${width - 2 * r}q${r} 0 ${r} ${r}V${bottom}z`} />;
}
