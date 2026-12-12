import { Component, DestroyRef, inject, OnInit, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormsModule } from '@angular/forms';
import { Router } from '@angular/router';
import { finalize, take } from 'rxjs';
import { Preferences as PreferencesData } from '../../core/ready-room.models';
import { apiErrorMessage, ReadyRoomApi } from '../../core/ready-room.service';
import { SidePanel } from '../../shared/side-panel';

@Component({
  selector: 'app-preferences',
  imports: [FormsModule, SidePanel],
  templateUrl: './preferences.html',
})
export class Preferences implements OnInit {
  private readonly api = inject(ReadyRoomApi);
  private readonly router = inject(Router);
  private readonly destroyRef = inject(DestroyRef);
  protected readonly draft = signal<PreferencesData | null>(null);
  protected readonly saving = signal(false);
  protected readonly error = signal('');
  protected readonly feedback = signal('');
  protected readonly resetEnabled = signal(false);
  protected readonly resetting = signal(false);
  protected readonly resetError = signal('');
  protected readonly days = [
    'Monday',
    'Tuesday',
    'Wednesday',
    'Thursday',
    'Friday',
    'Saturday',
    'Sunday',
  ];
  protected readonly zones = ['UTC', ...Intl.supportedValuesOf('timeZone')];

  ngOnInit(): void {
    this.load();
    this.api
      .demoCapabilities()
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: ({ reset_enabled }) => this.resetEnabled.set(reset_enabled),
        error: () => this.resetEnabled.set(false),
      });
  }

  protected confirmReset(panel: SidePanel): void {
    if (!this.resetEnabled() || !panel.visible() || this.resetting()) return;
    this.resetError.set('');
    this.resetting.set(true);
    this.api
      .resetDemo()
      .pipe(
        takeUntilDestroyed(this.destroyRef),
        finalize(() => this.resetting.set(false)),
      )
      .subscribe({
        next: () => {
          panel.dismiss();
          void this.router.navigate(['/']);
        },
        error: (error: unknown) =>
          this.resetError.set(`Could not reset the demonstration data. ${apiErrorMessage(error)}`),
      });
  }

  protected load(): void {
    this.error.set('');
    this.api.preferences.pipe(take(1), takeUntilDestroyed(this.destroyRef)).subscribe({
      next: (p) => this.updateDraft(p),
      error: (error: unknown) =>
        this.error.set(`Could not load preferences. ${apiErrorMessage(error)}`),
    });
  }

  private updateDraft(value: PreferencesData): void {
    this.draft.set({ ...value, working_days: [...value.working_days] });
  }

  protected toggleDay(day: number, checked: boolean): void {
    const current = this.draft();
    if (!current) return;
    this.draft.set({
      ...current,
      working_days: checked
        ? [...current.working_days, day].sort((a, b) => a - b)
        : current.working_days.filter((value) => value !== day),
    });
  }

  protected save(event: Event, draft: PreferencesData): void {
    event.preventDefault();
    if (this.saving()) return;
    this.error.set('');
    this.feedback.set('');
    const display_name = draft.display_name.trim();
    const timezone = draft.timezone.trim();
    if (!display_name) {
      this.error.set('Enter a display name.');
      return;
    }
    if (!draft.working_days.length) {
      this.error.set('Select at least one working day.');
      return;
    }
    const seconds = (time: string) => {
      const [hours, minutes, secs = 0] = time.split(':').map(Number);
      return hours * 3600 + minutes * 60 + secs;
    };
    if (
      !draft.workday_start ||
      !draft.workday_end ||
      seconds(draft.workday_end) <= seconds(draft.workday_start)
    ) {
      this.error.set('The workday must end after it starts.');
      return;
    }
    if (
      !Number.isInteger(draft.capacity_reserve_percent) ||
      draft.capacity_reserve_percent < 0 ||
      draft.capacity_reserve_percent > 100
    ) {
      this.error.set('Enter a whole-number capacity reserve between 0 and 100.');
      return;
    }
    this.saving.set(true);
    this.api
      .updatePreferences({ ...draft, timezone, display_name })
      .pipe(
        takeUntilDestroyed(this.destroyRef),
        finalize(() => this.saving.set(false)),
      )
      .subscribe({
        next: (saved) => {
          this.updateDraft(saved);
          this.feedback.set('Preferences saved. The Scan will use your updated working time.');
        },
        error: (error: unknown) =>
          this.error.set(`Could not save preferences. ${apiErrorMessage(error)}`),
      });
  }
}
