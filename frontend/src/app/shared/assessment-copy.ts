import { Assessment } from '../core/ready-room.models';
import { dateLabel, duration, localDay, timestampLabel } from './format';

export function localDateCopy(date: string, today: string): string {
  const days = (Date.parse(date) - Date.parse(today)) / 86_400_000;
  if (days === 0) return 'today';
  if (days === 1) return 'tomorrow';
  if (days > 1 && days < 7) {
    return new Intl.DateTimeFormat('en-US', { weekday: 'long', timeZone: 'UTC' }).format(
      new Date(date),
    );
  }
  return dateLabel(date);
}

export function deadlineCopy(instant: string, zone: string, today: string): string {
  const label = timestampLabel(instant, zone);
  const date = localDay(instant, zone);
  const days = (Date.parse(date) - Date.parse(today)) / 86_400_000;
  if (days < 0 || days >= 7) return label;
  const time = new Intl.DateTimeFormat('en-US', {
    hour: 'numeric',
    minute: '2-digit',
    timeZone: zone,
  }).format(new Date(instant));
  return `${localDateCopy(date, today)} at ${time}`;
}

export function assessmentCopy(item: Assessment): string {
  const {
    classification,
    remaining_effort_minutes: remaining,
    allocated_minutes: fits,
    unallocated_minutes: shortfall,
  } = item;
  if (classification === 'AT_RISK' && remaining !== null && fits !== null && shortfall !== null) {
    return `${duration(fits)} of the ${duration(remaining)} remaining fits before the deadline. You’ll need about ${duration(shortfall)} more.`;
  }
  if (classification === 'OVERDUE' && remaining !== null && fits !== null) {
    return `The deadline has passed with ${duration(remaining)} left. About ${duration(fits)} fits after other deadlines are accounted for.`;
  }
  if (classification === 'NEEDS_ATTENTION') return 'Plan to start or continue this work today.';
  if (classification === 'ON_HORIZON' && item.attention_date) {
    return `Plan to start by ${dateLabel(item.attention_date)}.`;
  }
  return item.explanation;
}
