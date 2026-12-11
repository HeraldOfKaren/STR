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
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, ParamMap, Router } from '@angular/router';
import {
  catchError,
  combineLatest,
  EMPTY,
  finalize,
  map,
  merge,
  of,
  startWith,
  Subject,
  switchMap,
  tap,
} from 'rxjs';
import { Assessment, Commitment, isActive, statusLabel } from '../../core/ready-room.models';
import { apiErrorMessage, ReadyRoomApi } from '../../core/ready-room.service';
import {
  deadlineInstant,
  duration,
  intervalLabel,
  timestampLabel,
  wallTime,
} from '../../shared/format';
import { SidePanel } from '../../shared/side-panel';
import { CommitmentDetail } from '../commitment-detail/commitment-detail';

@Component({
  selector: 'app-inventory',
  imports: [CommitmentDetail, SidePanel, FormsModule],
  templateUrl: './inventory.html',
})
export class Inventory implements OnInit {
  private readonly api = inject(ReadyRoomApi);
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly destroyRef = inject(DestroyRef);
  private readonly detail = viewChild(CommitmentDetail);
  private readonly heading = viewChild.required<ElementRef<HTMLElement>>('heading');
  private readonly injector = inject(Injector);
  private readonly reload = new Subject<void>();
  private readonly review = new Subject<number>();
  protected readonly items = signal<Commitment[] | null>(null);
  protected readonly timezone = signal<string | null>(null);
  protected readonly loading = signal(false);
  protected readonly error = signal('');
  protected readonly filterError = signal('');
  protected readonly selected = signal<Commitment | null>(null);
  protected readonly assessment = signal<Assessment | undefined>(undefined);
  protected readonly detailTitle = computed(
    () => this.detail()?.title() ?? this.selected()?.title ?? 'Commitment',
  );
  protected readonly detailSaving = computed(() => this.detail()?.saving() ?? false);
  protected readonly statusLabel = statusLabel;
  protected readonly duration = duration;
  protected readonly timestampLabel = timestampLabel;
  protected readonly intervalLabel = intervalLabel;
  protected search = '';
  protected status = 'active';
  protected type = '';
  protected from = '';
  protected to = '';
  protected window = false;

  ngOnInit(): void {
    if (this.route.snapshot.queryParamMap.get('review') === 'workload') {
      afterNextRender(() => this.heading().nativeElement.focus(), { injector: this.injector });
    }
    const location = this.route.queryParamMap;
    merge(this.reload, this.api.changed)
      .pipe(
        startWith(undefined),
        switchMap(() =>
          combineLatest([location, this.api.preferences]).pipe(
            switchMap(([query, preferences]) => this.load(query, preferences.timezone)),
            catchError((error: unknown) => {
              this.error.set(apiErrorMessage(error));
              return EMPTY;
            }),
          ),
        ),
        takeUntilDestroyed(this.destroyRef),
      )
      .subscribe();
    this.review
      .pipe(
        switchMap((id) =>
          this.api.scan().pipe(
            catchError(() => of(null)),
            map((scan) => scan?.assessments.find((item) => item.commitment_id === id)),
          ),
        ),
        takeUntilDestroyed(this.destroyRef),
      )
      .subscribe((item) => this.assessment.set(item));
  }

  private load(query: ParamMap, zone: string) {
    this.timezone.set(zone);
    const status = query.get('status') ?? 'active';
    this.status = ['active', 'COMPLETED', 'CANCELLED', 'OBE', 'all'].includes(status)
      ? status
      : 'active';
    const type = query.get('type') ?? '';
    this.type = ['FIXED', 'FLEXIBLE'].includes(type) ? type : '';
    this.search = query.get('search') ?? '';
    const from = this.readInstant(query.get('from_at'));
    const to = this.readInstant(query.get('to_at'));
    this.from = from ? wallTime(from, zone) : '';
    this.to = to ? wallTime(to, zone) : '';
    this.window = query.get('review') === 'workload';
    const params: Record<string, string> = {};
    if (this.search.trim()) params['search'] = this.search.trim();
    if (this.type) params['commitment_type'] = this.type;
    if (this.status !== 'active' && this.status !== 'all') params['status'] = this.status;
    if (from) params['from_at'] = from;
    if (to) params['to_at'] = to;
    this.error.set('');
    this.loading.set(true);
    const active = this.status === 'active';
    return this.api.commitments(params).pipe(
      finalize(() => this.loading.set(false)),
      catchError((error: unknown) => {
        this.error.set(`Could not load commitments. ${apiErrorMessage(error)}`);
        return EMPTY;
      }),
      tap((items) => this.items.set(active ? items.filter(isActive) : items)),
    );
  }

  private readInstant(value: string | null): string | null {
    return value && /(?:Z|[+-]\d{2}:\d{2})$/.test(value) && Number.isFinite(Date.parse(value))
      ? value
      : null;
  }

  protected apply(event: Event): void {
    event.preventDefault();
    const zone = this.timezone();
    if (!zone) return;
    this.filterError.set('');
    try {
      const prior = this.route.snapshot.queryParamMap;
      const parse = (value: string, key: string) => {
        const old = this.readInstant(prior.get(key));
        return value
          ? old && wallTime(old, zone) === value
            ? old
            : deadlineInstant(value, zone)
          : null;
      };
      const from_at = parse(this.from, 'from_at');
      const to_at = parse(this.to, 'to_at');
      if (from_at && to_at && Date.parse(from_at) > Date.parse(to_at))
        throw new Error('The end of the range must follow its start.');
      void this.router.navigate([], {
        relativeTo: this.route,
        queryParams: {
          status: this.status === 'active' ? null : this.status,
          type: this.type || null,
          search: this.search.trim() || null,
          from_at,
          to_at,
        },
      });
    } catch (error) {
      this.filterError.set((error as Error).message);
    }
  }

  protected clear(): void {
    this.filterError.set('');
    if (this.route.snapshot.queryParamMap.keys.length) {
      void this.router.navigate([], { relativeTo: this.route, queryParams: {} });
    } else {
      this.retry();
    }
  }

  protected retry(): void {
    this.reload.next();
  }

  protected open(item: Commitment, panel: SidePanel, event: Event): void {
    this.selected.set(item);
    this.assessment.set(undefined);
    panel.open(event);
    this.review.next(item.id);
  }

  protected refreshDetail(id: number): void {
    this.retry();
    this.review.next(id);
  }
}
