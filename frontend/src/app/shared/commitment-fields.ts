import { Component, input, model } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { CommitmentDraft, CommitmentType, Importance } from '../core/ready-room.models';
import { deadlineInstant, wallTime } from './format';

export interface CommitmentForm {
  title: string;
  type: CommitmentType;
  start: string;
  end: string;
  due: string;
  effort: number | null;
  importance: Importance;
  description: string;
  original?: Pick<CommitmentDraft, 'start_at' | 'end_at' | 'due_at'>;
  fixedEffort?: number | null;
}

export function commitmentForm(item?: CommitmentDraft, zone?: string): CommitmentForm {
  const local = (instant?: string | null) => (instant && zone ? wallTime(instant, zone) : '');
  return {
    title: item?.title ?? '',
    type: item?.commitment_type ?? 'FLEXIBLE',
    start: local(item?.start_at),
    end: local(item?.end_at),
    due: local(item?.due_at),
    effort: item?.estimated_effort_minutes ?? 30,
    importance: item?.importance ?? 'NORMAL',
    description: item?.description ?? '',
    original: item,
    fixedEffort: item?.commitment_type === 'FIXED' ? item.estimated_effort_minutes : null,
  };
}

export function commitmentPayload(form: CommitmentForm, zone: string): CommitmentDraft {
  const title = form.title.trim();
  if (!title) throw new Error('Enter a title.');
  const base = {
    title,
    description: form.description.trim() || null,
    commitment_type: form.type,
    importance: form.importance,
  };
  const instant = (value: string, original?: string | null) =>
    original && wallTime(original, zone) === value ? original : deadlineInstant(value, zone);
  if (form.type === 'FIXED') {
    if (!form.start || !form.end)
      throw new Error('Enter a start and end time for the appointment.');
    const start_at = instant(form.start, form.original?.start_at);
    const end_at = instant(form.end, form.original?.end_at);
    if (Date.parse(end_at) <= Date.parse(start_at))
      throw new Error('End time must be later than the start time.');
    return {
      ...base,
      start_at,
      end_at,
      due_at: null,
      estimated_effort_minutes: form.fixedEffort ?? null,
    };
  }
  if (
    form.effort === null ||
    !Number.isInteger(form.effort) ||
    form.effort <= 0 ||
    form.effort > 2147483647
  ) {
    throw new Error('Enter a positive whole number of minutes.');
  }
  return {
    ...base,
    start_at: null,
    end_at: null,
    due_at: form.due ? instant(form.due, form.original?.due_at) : null,
    estimated_effort_minutes: form.effort,
  };
}

@Component({
  selector: 'app-commitment-fields',
  imports: [FormsModule],
  templateUrl: './commitment-fields.html',
})
export class CommitmentFields {
  readonly value = model.required<CommitmentForm>();
  readonly timezone = input.required<string>();
  readonly proposal = input(false);
  protected readonly standalone = { standalone: true };

  protected update<K extends keyof CommitmentForm>(field: K, value: CommitmentForm[K]): void {
    this.value.update((current) => ({ ...current, [field]: value }));
  }
}
