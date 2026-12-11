import { Component, computed, DestroyRef, inject, OnInit, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { finalize, forkJoin, take } from 'rxjs';
import { ScanResult } from '../../core/ready-room.models';
import { apiErrorMessage, ReadyRoomApi } from '../../core/ready-room.service';
import { deadlineCopy, localDateCopy } from '../../shared/assessment-copy';
import { dateLabel, duration, intervalLabel, timestampLabel } from '../../shared/format';
import { Icon } from '../../shared/icon';
import { PREVIEW_LIMIT, scanView } from '../scan/scan-view';

@Component({
  selector: 'app-daily-brief',
  imports: [Icon],
  templateUrl: './daily-brief.html',
  styleUrl: './daily-brief.css',
})
export class DailyBrief implements OnInit {
  private readonly api = inject(ReadyRoomApi);
  private readonly destroyRef = inject(DestroyRef);
  protected readonly scan = signal<ScanResult | null>(null);
  protected readonly name = signal('');
  protected readonly loading = signal(false);
  protected readonly error = signal('');
  protected readonly view = computed(() => {
    const scan = this.scan();
    return scan ? scanView(scan) : null;
  });
  protected readonly limit = PREVIEW_LIMIT;
  protected readonly dateLabel = dateLabel;
  protected readonly duration = duration;
  protected readonly intervalLabel = intervalLabel;
  protected readonly timestampLabel = timestampLabel;
  protected readonly deadlineCopy = deadlineCopy;
  protected readonly localDateCopy = localDateCopy;

  ngOnInit(): void {
    this.load();
    this.api.changed.pipe(takeUntilDestroyed(this.destroyRef)).subscribe(() => this.load());
  }

  protected load(): void {
    if (this.loading()) return;
    this.error.set('');
    this.loading.set(true);
    forkJoin({ scan: this.api.scan(), preferences: this.api.preferences.pipe(take(1)) })
      .pipe(
        takeUntilDestroyed(this.destroyRef),
        finalize(() => this.loading.set(false)),
      )
      .subscribe({
        next: ({ scan, preferences }) => {
          this.scan.set(scan);
          this.name.set(preferences.display_name);
        },
        error: (error: unknown) =>
          this.error.set(`Could not load the daily brief. ${apiErrorMessage(error)}`),
      });
  }

  protected print(): void {
    window.print();
  }
}
