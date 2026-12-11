const dateStyle: Intl.DateTimeFormatOptions = { month: 'short', day: 'numeric' };
const timeStyle: Intl.DateTimeFormatOptions = { hour: 'numeric', minute: '2-digit' };

export function localDay(instant: string, timeZone: string): string {
  return wallTime(instant, timeZone).slice(0, 10);
}

export function dateLabel(date: string, long = false): string {
  const options: Intl.DateTimeFormatOptions = long
    ? { weekday: 'long', month: 'long', day: 'numeric', year: 'numeric' }
    : { weekday: 'short', ...dateStyle };
  return new Intl.DateTimeFormat('en-US', { ...options, timeZone: 'UTC' }).format(
    new Date(`${date}T00:00:00Z`),
  );
}

export function timestampLabel(instant: string, timeZone: string): string {
  return new Intl.DateTimeFormat('en-US', { ...dateStyle, ...timeStyle, timeZone }).format(
    new Date(instant),
  );
}

export function intervalLabel(
  start: string,
  end: string,
  timeZone: string,
  withDate = true,
): string {
  if (localDay(start, timeZone) !== localDay(end, timeZone)) {
    return `${timestampLabel(start, timeZone)} – ${timestampLabel(end, timeZone)}`;
  }
  const formatter = new Intl.DateTimeFormat('en-US', { ...timeStyle, timeZone });
  const interval = formatter.formatRange(new Date(start), new Date(end));
  return withDate ? `${dateLabel(localDay(start, timeZone))} · ${interval}` : interval;
}

export function duration(minutes: number): string {
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  return [hours ? `${hours} hr` : '', rest || !hours ? `${rest} min` : '']
    .filter(Boolean)
    .join(' ');
}

export function hourOfDay(instant: string, timeZone: string): number {
  return Number(wallTime(instant, timeZone).slice(11, 13));
}

export function wallTime(instant: string, timeZone: string): string {
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23',
  }).formatToParts(new Date(instant));
  const fields = Object.fromEntries(parts.map(({ type, value }) => [type, value]));
  return `${fields['year']}-${fields['month']}-${fields['day']}T${fields['hour']}:${fields['minute']}`;
}

export function deadlineInstant(value: string, timeZone: string): string {
  const nominal = Date.parse(`${value}Z`);
  if (!Number.isFinite(nominal)) throw new Error('Choose a valid date and time.');
  // Sample offsets on both sides of the chosen day so repeated and skipped DST hours are detected.
  const offsets = new Set(
    [-24, 0, 24].map((hours) => {
      const sample = nominal + hours * 3_600_000;
      return Date.parse(`${wallTime(new Date(sample).toISOString(), timeZone)}Z`) - sample;
    }),
  );
  const matches = [...offsets]
    .map((offset) => new Date(nominal - offset).toISOString())
    .filter((instant) => wallTime(instant, timeZone) === value);
  if (matches.length !== 1)
    throw new Error('That local time is skipped or repeated. Choose another time.');
  return matches[0];
}
