import { type ComponentProps, type ReactNode, useState } from 'react';
import { toast } from './toast';

export function Field({ label, note, ...input }: { label: string; note?: ReactNode } & ComponentProps<'input'>) {
  return <label className="grid gap-1 font-medium">{label}<input className="input" {...input} />{note && <small className="note font-normal">{note}</small>}</label>;
}

/** For names of networks, users and servers, which browsers must not correct. */
export const EXACT = { autoComplete: 'off', autoCapitalize: 'none', spellCheck: false } as const;

export function Check({ label, note, ...input }: { label: string; note?: string } & ComponentProps<'input'>) {
  return (
    <label className="flex items-start gap-2.5">
      <input type="checkbox" className="mt-0.5 size-5 shrink-0 accent-accent" {...input} />
      <span>{label}{note && <span className="note block">{note}</span>}</span>
    </label>
  );
}

/** One line in the settings. */
export function Setting({ title, note, htmlFor, children }: { title: string; note?: ReactNode; htmlFor?: string; children: ReactNode }) {
  const Title = htmlFor ? 'label' : 'div';
  return (
    <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2.5 py-4">
      <Title htmlFor={htmlFor} className="grid min-w-[55%] flex-1 font-medium sm:min-w-64">{title}{note && <small className="note font-normal">{note}</small>}</Title>
      {children}
    </div>
  );
}

type SwitchProps = { checked: boolean; onChange: (on: boolean) => Promise<unknown> } & Omit<ComponentProps<'input'>, 'onChange' | 'checked'>;

/** Shows the new position at once, and the saved one as soon as the server has answered. */
export function Switch({ checked, onChange, ...input }: SwitchProps) {
  const [wanted, setWanted] = useState<boolean | null>(null);
  return (
    <input type="checkbox" role="switch" checked={wanted ?? checked}
      onChange={async (e) => {
        setWanted(e.target.checked);
        await onChange(e.target.checked);
        setWanted(null);
      }}
      className="relative h-8 w-13 shrink-0 appearance-none rounded-full bg-muted/75 transition-colors checked:bg-accent after:absolute after:top-1 after:left-1 after:size-6 after:rounded-full after:bg-surface after:transition-transform checked:after:translate-x-5"
      {...input} />
  );
}

type SavedInputProps = { value: string | number; onSave: (value: string) => Promise<unknown> } & Omit<ComponentProps<'input'>, 'value' | 'onChange'>;

/** Saves when it is left or Enter is pressed, not after every keystroke. */
export function SavedInput({ value, onSave, className = '', ...input }: SavedInputProps) {
  const [draft, setDraft] = useState<string | null>(null);
  const leave = async (el: HTMLInputElement) => {
    if (draft !== null && draft !== String(value)) {
      if (el.checkValidity() && draft.trim()) await onSave(draft);
      else toast('That value isn’t possible, so nothing was changed.');
    }
    setDraft(null);
  };
  return (
    <input className={`input ${className}`} value={draft ?? value} onChange={(e) => setDraft(e.target.value)}
      onBlur={(e) => leave(e.target)} onKeyDown={(e) => { if (e.key === 'Enter') e.currentTarget.blur(); }} {...input} />
  );
}
