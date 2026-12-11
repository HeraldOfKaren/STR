import { Component, DestroyRef, inject, OnInit, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormsModule } from '@angular/forms';
import { catchError, finalize, forkJoin, map, Observable, of, switchMap, take } from 'rxjs';
import { isActive, Recurrence, RecurrenceDraft } from '../../core/ready-room.models';
import { apiErrorMessage, ReadyRoomApi } from '../../core/ready-room.service';
import { duration, localDay, timestampLabel } from '../../shared/format';
import { Icon } from '../../shared/icon';
import { SidePanel } from '../../shared/side-panel';

@Component({
  selector: 'app-rhythms',
  imports: [FormsModule, Icon, SidePanel],
  templateUrl: './rhythms.html',
})
export class Rhythms implements OnInit {
  private readonly api = inject(ReadyRoomApi);
  private readonly destroyRef = inject(DestroyRef);
  protected readonly items = signal<Recurrence[] | null>(null);
  protected readonly form = signal<RecurrenceDraft | null>(null);
  protected readonly editingId = signal<number | null>(null);
  protected readonly upcoming = signal(new Map<number, string>());
  protected readonly timezone = signal<string | null>(null);
  protected readonly loading = signal(false);
  protected readonly saving = signal(false);
  protected readonly error = signal('');
  protected readonly editError = signal('');
  protected readonly feedback = signal('');
  protected readonly frequencies = {
    DAILY: 'Daily',
    WEEKLY: 'Weekly',
    MONTHLY: 'Monthly',
    QUARTERLY: 'Quarterly',
  };
  protected readonly timestampLabel = timestampLabel;
  protected readonly duration = duration;

  ngOnInit(): void {
    this.load();
    this.api.changed.pipe(takeUntilDestroyed(this.destroyRef)).subscribe(() => this.load());
  }

  protected load(): void {
    if (this.loading()) return;
    this.error.set('');
    this.loading.set(true);
    const now = new Date().toISOString();
    forkJoin({
      items: this.api.recurrences(),
      preferences: this.api.preferences.pipe(take(1)),
    })
      .pipe(
        switchMap(({ items, preferences }) =>
          this.api.commitments({ from_at: now }).pipe(
            catchError(() => of([])),
            map((commitments) => ({ items, preferences, commitments })),
          ),
        ),
        takeUntilDestroyed(this.destroyRef),
        finalize(() => this.loading.set(false)),
      )
      .subscribe({
        next: ({ items, preferences, commitments }) => {
          this.items.set(items);
          this.timezone.set(preferences.timezone);
          const upcoming = new Map<number, string>();
          for (const item of commitments) {
            const instant = item.start_at ?? item.due_at;
            if (
              item.recurrence_id === null ||
              !instant ||
              Date.parse(instant) < Date.parse(now) ||
              !isActive(item)
            )
              continue;
            const previous = upcoming.get(item.recurrence_id);
            if (!previous || Date.parse(instant) < Date.parse(previous))
              upcoming.set(item.recurrence_id, instant);
          }
          this.upcoming.set(upcoming);
        },
        error: (error: unknown) =>
          this.error.set(`Could not load Rhythms. ${apiErrorMessage(error)}`),
      });
  }

  protected timeLabel(localTime: string): string {
    return new Intl.DateTimeFormat('en-US', {
      hour: 'numeric',
      minute: '2-digit',
      timeZone: 'UTC',
    }).format(new Date(`2000-01-01T${localTime}Z`));
  }

  protected open(panel: SidePanel, event: Event, item?: Recurrence): void {
    this.editingId.set(item?.id ?? null);
    this.editError.set('');
    if (item) {
      this.form.set({ ...item });
    } else {
      this.form.set({
        title: '',
        description: '',
        commitment_type: 'FLEXIBLE',
        importance: 'NORMAL',
        estimated_effort_minutes: 30,
        frequency: 'WEEKLY',
        anchor_date: localDay(new Date().toISOString(), this.timezone()!),
        local_time: '09:00',
        duration_minutes: 30,
        active: true,
      });
    }
    panel.open(event);
  }

  protected save(event: Event, panel: SidePanel, form: RecurrenceDraft): void {
    event.preventDefault();
    if (this.saving() || this.loading()) return;
    const title = form.title.trim();
    const fixed = form.commitment_type === 'FIXED';
    const effort = fixed ? form.duration_minutes : form.estimated_effort_minutes;
    if (
      !title ||
      !form.anchor_date ||
      !form.local_time ||
      effort === null ||
      !Number.isInteger(effort) ||
      effort < 1
    ) {
      this.editError.set('Enter a title, start date, time, and a positive number of minutes.');
      return;
    }
    const draft: RecurrenceDraft = {
      title,
      description: form.description?.trim() || null,
      frequency: form.frequency,
      commitment_type: form.commitment_type,
      importance: form.importance,
      anchor_date: form.anchor_date,
      local_time: form.local_time,
      active: form.active,
      estimated_effort_minutes: fixed ? null : effort,
      duration_minutes: fixed ? effort : null,
    };
    const id = this.editingId();
    this.mutate(
      id === null ? this.api.createRecurrence(draft) : this.api.editRecurrence(id, draft),
      id === null ? 'Rhythm added.' : 'Rhythm updated.',
      panel,
    );
  }

  protected toggle(item: Recurrence): void {
    this.mutate(
      this.api.editRecurrence(item.id, { active: !item.active }),
      item.active ? 'Rhythm paused.' : 'Rhythm activated.',
    );
  }

  private mutate(request: Observable<Recurrence>, message: string, panel?: SidePanel): void {
    if (this.saving() || this.loading()) return;
    this.saving.set(true);
    this.error.set('');
    this.editError.set('');
    this.feedback.set('');
    request
      .pipe(
        takeUntilDestroyed(this.destroyRef),
        finalize(() => this.saving.set(false)),
      )
      .subscribe({
        next: (saved) => {
          this.items.update((current) => {
            const items = current ?? [];
            return items.some((item) => item.id === saved.id)
              ? items.map((item) => (item.id === saved.id ? saved : item))
              : [...items, saved];
          });
          this.feedback.set(message);
          panel?.dismiss();
          this.api.refreshWorkspace();
        },
        error: (error: unknown) =>
          (panel ? this.editError : this.error).set(
            `Could not save the rhythm. ${apiErrorMessage(error)}`,
          ),
      });
  }
}
