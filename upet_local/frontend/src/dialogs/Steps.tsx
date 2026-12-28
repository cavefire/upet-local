/** Progress through named steps, in their order. */
export function Steps<T extends string>({ steps, now }: { steps: Record<T, string>; now: T }) {
  const names = Object.keys(steps) as T[], current = names.indexOf(now);
  return (
    <ul aria-live="polite" className="grid gap-2.5">
      {names.map((name, i) => (
        <li key={name} aria-current={i === current ? 'step' : undefined} className={`flex items-center gap-2.5 ${i === current ? 'font-semibold' : i > current ? 'text-muted' : ''}`}>
          <span className={`size-4.5 shrink-0 rounded-full border-2 ${i < current ? 'border-good bg-good' : i === current ? 'animate-spin border-accent border-r-transparent' : 'border-line'}`} />
          {steps[name]}
        </li>
      ))}
    </ul>
  );
}
