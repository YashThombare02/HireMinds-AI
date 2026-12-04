/**
 * The API returns UTC timestamps without a timezone marker ("2026-12-04T13:00:03").
 * `new Date()` reads such a string as LOCAL time, so a browser at UTC+5:30 sees every
 * deadline five and a half hours early (an interview "time is up" the moment it starts).
 * Treat a timestamp with no zone as UTC.
 */
const HAS_ZONE = /(Z|[+-]\d{2}:?\d{2})$/i;

export function parseServerDate(value: string | number | Date): Date {
  if (typeof value !== 'string') return new Date(value);
  const text = value.trim();
  // Date-only values ("2026-12-04") are already unambiguous; only fix full timestamps.
  if (!text.includes('T') && !text.includes(' ')) return new Date(text);
  return new Date(HAS_ZONE.test(text) ? text : `${text.replace(' ', 'T')}Z`);
}
