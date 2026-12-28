// Buttons, cards and other small parts.
import type { ComponentProps, ReactNode } from 'react';

const VARIANTS = {
  normal: 'border-line bg-surface hover:enabled:bg-sunken',
  primary: 'border-accent bg-accent text-accent-ink hover:enabled:opacity-90',
  danger: 'border-line bg-surface text-bad hover:enabled:bg-sunken',
  'danger-primary': 'border-bad bg-bad text-surface hover:enabled:opacity-90',
  quiet: 'border-transparent text-accent hover:enabled:bg-sunken',
};
type Variant = keyof typeof VARIANTS;
const buttonClass = (variant: Variant) =>
  `inline-flex min-h-11 items-center justify-center gap-2 rounded-lg border px-4.5 py-2 font-semibold disabled:opacity-50 ${VARIANTS[variant]}`;

export function Button({ variant = 'normal', className = '', ...props }: ComponentProps<'button'> & { variant?: Variant }) {
  return <button type="button" className={`${buttonClass(variant)} ${className}`} {...props} />;
}

export function LinkButton({ variant = 'normal', ...props }: ComponentProps<'a'> & { variant?: Variant }) {
  return <a className={buttonClass(variant)} {...props} />;
}

export function Card({ title, aside, className = '', children }: { title?: ReactNode; aside?: ReactNode; className?: string; children: ReactNode }) {
  return (
    <section className={`grid min-w-0 content-start gap-3 rounded-2xl border border-line bg-surface p-5 ${className}`}>
      {title && <div className="flex flex-wrap items-center justify-between gap-3"><h2>{title}</h2>{aside}</div>}
      {children}
    </section>
  );
}

export const Actions = ({ children }: { children: ReactNode }) => <div className="flex flex-wrap gap-2.5">{children}</div>;

export const List = ({ children }: { children: ReactNode }) => <ul className="divide-y divide-line">{children}</ul>;
export const Item = ({ children }: { children: ReactNode }) => <li className="flex min-w-0 items-center gap-3 py-3">{children}</li>;

export function Dot({ on }: { on: boolean }) {
  return <span className={`inline-block size-2.5 shrink-0 rounded-full ${on ? 'bg-good' : 'border-2 border-bad'}`} />;
}

export function Facts({ children }: { children: ReactNode }) {
  return <dl className="grid grid-cols-[repeat(auto-fit,minmax(8.5rem,1fr))] gap-x-6 gap-y-4">{children}</dl>;
}

export function Fact({ name, note, small, children }: { name: string; note?: string; small?: boolean; children: ReactNode }) {
  return (
    <div>
      <dt className="note">{name}</dt>
      <dd className={`font-semibold wrap-anywhere ${small ? '' : 'text-xl'}`}>{children}{note && <small className="note block font-normal">{note}</small>}</dd>
    </div>
  );
}

export function Choice<T extends string | number>({ label, options, value, onChange }: { label: string; options: [T, string][]; value: T; onChange: (value: T) => void }) {
  return (
    <div role="group" aria-label={label} className="inline-flex rounded-lg border border-line bg-sunken p-0.5">
      {options.map(([key, text]) => (
        <button key={key} type="button" aria-pressed={key === value} onClick={() => onChange(key)}
          className="min-h-9.5 rounded-md px-3.5 font-semibold text-muted aria-pressed:bg-surface aria-pressed:text-ink aria-pressed:ring-1 aria-pressed:ring-line">
          {text}
        </button>
      ))}
    </div>
  );
}

export const PERIODS: [number, string][] = [[7, '7 days'], [30, '30 days'], [90, '90 days'], [365, '1 year']];
