import {
  afterNextRender,
  Component,
  computed,
  DestroyRef,
  ElementRef,
  inject,
  Injector,
  OnInit,
  signal,
  viewChild,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { RouterLink } from '@angular/router';
import { finalize } from 'rxjs';
import { Assessment, ScanResult } from '../../core/ready-room.models';
import { apiErrorMessage, ReadyRoomApi } from '../../core/ready-room.service';
import { assessmentCopy, deadlineCopy, localDateCopy } from '../../shared/assessment-copy';
import {
  dateLabel,
  deadlineInstant,
  duration,
  hourOfDay,
  intervalLabel,
  timestampLabel,
} from '../../shared/format';
import { Icon } from '../../shared/icon';
import { CommitmentDetail } from '../commitment-detail/commitment-detail';
import { PREVIEW_LIMIT, scanView, workloadSummary } from './scan-view';

type Group = 'workload' | 'reconciliation';
type Panel = { kind: Group } | { kind: 'commitment'; id: number; origin: Group | null };
type Expansion = 'attention' | 'horizon' | 'review';

@Component({
  selector: 'app-scan',
  imports: [Icon, CommitmentDetail, RouterLink],
  templateUrl: './scan.html',
  styleUrl: './scan.css',
})
export class ScanComponent implements OnInit {
  private readonly api = inject(ReadyRoomApi);
  private readonly destroyRef = inject(DestroyRef);
  private readonly injector = inject(Injector);
  private readonly dialog = viewChild.required<ElementRef<HTMLDialogElement>>('reviewPanel');
  private readonly pageHeading = viewChild.required<ElementRef<HTMLElement>>('pageHeading');
  private readonly detail = viewChild(CommitmentDetail);
  private opener: HTMLElement | null = null;
  private refreshQueued = false;

  protected readonly scan = signal<ScanResult | null>(null);
  protected readonly displayName = signal<string | null>(null);
  protected readonly loading = signal(false);
  protected readonly scanError = signal('');
  protected readonly actionError = signal('');
  protected readonly actionMessage = signal('');
  protected readonly completing = signal<number | null>(null);
  protected readonly expanded = signal<ReadonlySet<Expansion>>(new Set());
  protected readonly panel = signal<Panel | null>(null);
  protected readonly zone = computed(() => this.scan()?.timezone ?? 'UTC');
  protected readonly view = computed(() => {
    const current = this.scan();
    return current ? scanView(current) : null;
  });
  protected readonly greeting = computed(() => {
    const scan = this.scan();
    const name = this.displayName();
    if (!scan) return 'My Scan';
    const hour = hourOfDay(scan.as_of, scan.timezone);
    const period = hour < 12 ? 'morning' : hour < 18 ? 'afternoon' : 'evening';
    return `Good ${period}${name ? `, ${name}` : ''}.`;
  });
  protected readonly panelTitle = computed(() => {
    const panel = this.panel();
    if (panel?.kind === 'workload') return 'Review workload';
    if (panel?.kind === 'reconciliation') return 'Reconcile outstanding work';
    if (panel?.kind === 'commitment') {
      return this.detail()?.title() ?? this.assessment(panel.id)?.title ?? 'Commitment details';
    }
    return 'Review';
  });

  protected readonly limit = PREVIEW_LIMIT;
  protected readonly dateLabel = dateLabel;
  protected readonly duration = duration;
  protected readonly timestampLabel = timestampLabel;
  protected readonly intervalLabel = intervalLabel;
  protected readonly workloadSummary = workloadSummary;
  protected readonly assessmentCopy = assessmentCopy;
  protected readonly localDateCopy = localDateCopy;
  protected readonly deadlineCopy = deadlineCopy;
  protected readonly detailSaving = computed(() => this.detail()?.saving() ?? false);

  protected accommodated(item: Assessment): number {
    return item.remaining_effort_minutes
      ? (100 * (item.allocated_minutes ?? 0)) / item.remaining_effort_minutes
      : 0;
  }

  protected competingWindow(item: Assessment, current: ScanResult) {
    const overdue = item.classification === 'OVERDUE';
    return {
      review: 'workload',
      from_at: current.as_of,
      to_at: overdue
        ? deadlineInstant(`${current.horizon_end}T23:59`, current.timezone)
        : item.due_at,
    };
  }

  ngOnInit(): void {
    const anchor = this.api.consumeDemoResetAnchor();
    if (anchor) {
      this.actionMessage.set(
        `Demonstration data restored. Your workload is ready for the week ending ${dateLabel(anchor, true)}.`,
      );
      afterNextRender(() => this.pageHeading().nativeElement.focus(), { injector: this.injector });
    }
    this.refresh();
    this.api.changed.pipe(takeUntilDestroyed(this.destroyRef)).subscribe(() => this.refresh(true));
  }

  protected refresh(afterMutation = false): void {
    if (this.loading()) {
      if (afterMutation) this.refreshQueued = true;
      return;
    }
    if (!this.displayName()) {
      this.api.preferences.pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
        next: ({ display_name }) => this.displayName.set(display_name),
        error: () => this.displayName.set(null),
      });
    }
    this.loading.set(true);
    this.scanError.set('');
    this.api
      .scan()
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (scan) => {
          this.scan.set(scan);
          this.finishRefresh();
        },
        error: (error: unknown) => {
          this.scanError.set(`Could not refresh the Scan. ${apiErrorMessage(error)}`);
          this.finishRefresh();
        },
      });
  }

  private finishRefresh(): void {
    this.loading.set(false);
    if (!this.refreshQueued) return;
    this.refreshQueued = false;
    this.refresh();
  }

  protected toggle(section: Expansion): void {
    const next = new Set(this.expanded());
    if (next.has(section)) next.delete(section);
    else next.add(section);
    this.expanded.set(next);
  }

  protected assessment(id: number): Assessment | undefined {
    return this.scan()?.assessments.find((item) => item.commitment_id === id);
  }

  protected openGroup(kind: Group, event: MouseEvent): void {
    this.openPanel({ kind }, event);
  }

  protected openCommitment(id: number, event: MouseEvent): void {
    const panel = this.panel();
    const origin = panel && panel.kind !== 'commitment' ? panel.kind : null;
    this.openPanel({ kind: 'commitment', id, origin }, event);
  }

  private openPanel(panel: Panel, event: MouseEvent): void {
    const dialog = this.dialog().nativeElement;
    if (!dialog.open) {
      this.opener = event.currentTarget instanceof HTMLElement ? event.currentTarget : null;
    }
    this.panel.set(panel);
    this.focusPanelHeading();
  }

  private focusPanelHeading(): void {
    afterNextRender(
      () => {
        const dialog = this.dialog().nativeElement;
        if (!this.panel()) return;
        if (!dialog.open) dialog.showModal();
        dialog.scrollTop = 0;
        dialog.querySelector<HTMLElement>('#review-title')?.focus();
      },
      { injector: this.injector },
    );
  }

  protected backToGroup(kind: Group): void {
    this.panel.set({ kind });
    this.focusPanelHeading();
  }

  protected requestClose(event?: Event): void {
    event?.preventDefault();
    if (this.detail()?.saving()) return;
    this.dialog().nativeElement.close();
  }

  protected closed(): void {
    this.panel.set(null);
    const target = this.opener?.isConnected ? this.opener : this.pageHeading().nativeElement;
    target.focus();
    this.opener = null;
  }

  protected complete(item: Assessment, event: MouseEvent): void {
    if (this.completing() !== null) return;
    const trigger = event.currentTarget;
    this.actionError.set('');
    this.actionMessage.set('');
    this.completing.set(item.commitment_id);
    this.api
      .disposition(item.commitment_id, 'complete')
      .pipe(
        takeUntilDestroyed(this.destroyRef),
        finalize(() => this.completing.set(null)),
      )
      .subscribe({
        next: () => {
          this.refresh(true);
          this.actionMessage.set(`Completed: ${item.title}.`);
          if (
            trigger instanceof HTMLElement &&
            (document.activeElement === trigger || document.activeElement === document.body)
          ) {
            this.pageHeading().nativeElement.focus();
          }
        },
        error: (error: unknown) => {
          this.actionError.set(`Could not confirm completion. ${apiErrorMessage(error)}`);
          this.refresh(true);
        },
      });
  }
}
