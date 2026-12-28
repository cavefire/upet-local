export const REGIONS = { eu: 'Europe', na: 'America', asia: 'Asia and Pacific', ru: 'Russia' } as const;
export type Region = keyof typeof REGIONS;

const COUNTRIES: Record<Region, string[]> = {
  eu: 'AL AD AT BY BH BE BA BG HR CY CZ DK EE FO FI FR GE DE GI GR HU IS IE IT KW XK LV LI LT LU MT MD MC ME NL MK NO PT PL QA RO SE CH SA SM RS SK SI ES TR UA GB AE VA'.split(' '),
  na: 'US CA MX PR BR AR CL CO PE UY EC VE BO PY CR PA GT HN SV NI BZ DO CU HT JM TT BS BB GY SR'.split(' '),
  asia: 'JP KR AU NZ SG MY TH VN PH ID TW HK IN'.split(' '),
  ru: ['RU'],
};

export const regionOf = (country: string): Region =>
  (Object.keys(COUNTRIES) as Region[]).find((region) => COUNTRIES[region].includes(country)) ?? 'eu';

/** Sorted by name. */
export function countries(): { code: string; name: string }[] {
  const names = new Intl.DisplayNames('en', { type: 'region' });
  return Object.values(COUNTRIES).flat().map((code) => ({ code, name: names.of(code) ?? code })).sort((a, b) => a.name.localeCompare(b.name));
}

/** From the browser's language settings, or empty. */
export function likelyCountry(): string {
  const known = Object.values(COUNTRIES).flat();
  return navigator.languages.map((l) => l.split('-')[1] ?? '').find((c) => known.includes(c)) ?? '';
}
