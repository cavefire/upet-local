import { links } from '../api/client';
import type { Box, Cat } from '../api/types';

export const catColor = (cat?: Cat) => (cat ? `var(--cat-${cat.color})` : 'var(--muted)');

export function Portrait({ cat, small }: { cat?: Cat; small?: boolean }) {
  const size = small ? 'size-8' : 'size-11';
  if (cat?.photo) return <img src={links.photo(cat.id)} alt="" className={`${size} shrink-0 rounded-full bg-sunken object-cover`} />;
  return (
    <svg viewBox="0 0 42 42" aria-hidden className={`${size} shrink-0`}>
      <circle cx="21" cy="21" r="21" fill="var(--sunken)" />
      <path d="M10 25V9.500l6 4.500h10l6-4.500V25a11 9.500 0 0 1-22 0z" fill={catColor(cat)} />
      <circle cx="16.500" cy="22" r="1.700" fill="var(--surface)" />
      <circle cx="25.500" cy="22" r="1.700" fill="var(--surface)" />
      <path d="M19.500 26h3l-1.500 1.700z" fill="var(--surface)" />
    </svg>
  );
}

/** The box, with its drum turning while it works. */
export function BoxPicture({ box }: { box?: Box }) {
  const motion = box?.state !== 'running' ? '' : box.mode === 'flatten' ? 'motion-safe:animate-rock' : 'motion-safe:animate-turn';
  return (
    <svg viewBox="0 0 200 200" aria-hidden className="mx-auto block w-full max-w-52">
      <path d="M22 150h156l8 34a8 8 0 0 1-8 9H22a8 8 0 0 1-8-9z" fill="var(--accent-soft)" stroke="var(--accent)" strokeWidth="3" />
      <g className={`origin-[100px_100px] ${motion}`}>
        <circle cx="100" cy="100" r="84" fill="var(--accent)" />
        <circle cx="100" cy="100" r="66" fill="var(--drum)" />
        {box?.cat_inside && (
          <>
            <path d="M68 128V78l19 13h26l19-13v50a32 26 0 0 1-64 0z" fill="var(--accent)" />
            <circle cx="88" cy="116" r="4.500" fill="var(--drum)" />
            <circle cx="112" cy="116" r="4.500" fill="var(--drum)" />
          </>
        )}
        <path d="M40 128a66 66 0 0 0 120 0c-18-9-36 5-60 1s-42-9-60-1z" fill="var(--sand)" />
        {[0, 60, 120, 180, 240, 300].map((a) => <circle key={a} cx="100" cy="25" r="3.500" fill="var(--accent-soft)" transform={`rotate(${a} 100 100)`} />)}
      </g>
    </svg>
  );
}
