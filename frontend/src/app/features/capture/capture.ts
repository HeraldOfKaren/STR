import {
  afterNextRender,
  Component,
  computed,
  DestroyRef,
  ElementRef,
  inject,
  Injector,
  OnInit,
  output,
  signal,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { finalize, map, Observable } from 'rxjs';
import { CaptureSource, Proposal } from '../../core/ready-room.models';
import { apiErrorMessage, ReadyRoomApi } from '../../core/ready-room.service';
import {
  commitmentForm,
  CommitmentFields,
  CommitmentForm,
  commitmentPayload,
} from '../../shared/commitment-fields';
import { Icon } from '../../shared/icon';

type Mode = CaptureSource['source_type'] | 'MANUAL';
interface Review {
  id: number;
  form: CommitmentForm;
  proposal: Proposal;
}

@Component({
  selector: 'app-capture',
  imports: [Icon, CommitmentFields],
  templateUrl: './capture.html',
})
export class CapturePanel implements OnInit {
  private readonly api = inject(ReadyRoomApi);
  private readonly destroyRef = inject(DestroyRef);
  private readonly injector = inject(Injector);
  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);
  private extractionSource: CaptureSource | null = null;
  readonly captured = output<number>();
  readonly saving = signal(false);
  protected readonly mode = signal<Mode>('NOTE');
  protected readonly available = signal<boolean | null>(null);
  protected readonly capabilityError = signal('');
  protected readonly timezone = signal<string | null>(null);
  protected readonly preferenceError = signal('');
  protected readonly texts = signal({ NOTE: '', EMAIL: '' });
  protected readonly text = computed(() => {
    const mode = this.mode();
    return mode === 'MANUAL' ? '' : this.texts()[mode];
  });
  protected readonly keptSource = signal<CaptureSource | null>(null);
  protected readonly manual = signal(commitmentForm());
  protected readonly suggestions = signal<Review[] | null>(null);
  protected readonly uncertainties = signal<string[]>([]);
  protected readonly extracting = signal(false);
  protected readonly error = signal('');
  protected readonly modes: { value: Mode; label: string }[] = [
    { value: 'NOTE', label: 'Quick note' },
    { value: 'EMAIL', label: 'Paste email' },
    { value: 'MANUAL', label: 'Manual entry' },
  ];

  ngOnInit(): void {
    this.checkCapabilities();
    this.loadPreferences();
  }

  protected loadPreferences(): void {
    this.preferenceError.set('');
    this.api.preferences.pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      next: ({ timezone }) => this.timezone.set(timezone),
      error: () =>
        this.preferenceError.set('Could not load your timezone. Try again before saving.'),
    });
  }

  protected checkCapabilities(): void {
    this.capabilityError.set('');
    this.available.set(null);
    this.api
      .captureCapabilities()
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: ({ available }) => this.available.set(available),
        error: (error: unknown) => {
          this.available.set(false);
          this.capabilityError.set(`Could not check AI availability. ${apiErrorMessage(error)}`);
        },
      });
  }

  protected selectMode(mode: Mode): void {
    if (mode === this.mode() || this.saving() || this.extracting()) return;
    if (mode === 'MANUAL') {
      this.keptSource.set(this.source());
    }
    this.mode.set(mode);
    this.error.set('');
    this.suggestions.set(null);
  }

  protected updateText(value: string): void {
    const mode = this.mode();
    if (mode === 'MANUAL') return;
    this.texts.update((texts) => ({ ...texts, [mode]: value }));
    this.suggestions.set(null);
    this.error.set('');
  }

  private source(): CaptureSource | null {
    const source_type = this.mode();
    const source_text = this.text();
    return source_type !== 'MANUAL' && source_text.trim() ? { source_type, source_text } : null;
  }

  protected identify(event: Event): void {
    event.preventDefault();
    const zone = this.timezone();
    const source = this.source();
    if (!this.available() || !source || !zone || this.extracting()) return;
    this.extracting.set(true);
    this.suggestions.set(null);
    this.error.set('');
    this.api
      .extract(source)
      .pipe(
        takeUntilDestroyed(this.destroyRef),
        finalize(() => this.extracting.set(false)),
      )
      .subscribe({
        next: (result) => {
          this.extractionSource = source;
          this.uncertainties.set(result.uncertainties);
          this.suggestions.set(
            result.proposals.map((proposal, id) => ({
              id,
              proposal,
              form: commitmentForm(proposal, zone),
            })),
          );
          this.focus('#capture-suggestions');
        },
        error: (error: unknown) => this.showError(apiErrorMessage(error)),
      });
  }

  protected changeProposal(id: number, form: CommitmentForm): void {
    this.suggestions.update(
      (suggestions) =>
        suggestions?.map((item) => (item.id === id ? { ...item, form } : item)) ?? null,
    );
  }

  protected remove(id: number): void {
    this.suggestions.update((suggestions) => suggestions?.filter((item) => item.id !== id) ?? null);
    this.focus('#capture-suggestions');
  }

  protected saveManual(event: Event): void {
    event.preventDefault();
    const zone = this.timezone();
    if (!zone || this.saving()) return;
    try {
      const draft = commitmentPayload(this.manual(), zone);
      const source = this.keptSource();
      this.save(
        source
          ? this.api.confirmCapture(source, [draft]).pipe(map((items) => items.length))
          : this.api.createCommitment(draft).pipe(map(() => 1)),
      );
    } catch (error) {
      this.showError((error as Error).message);
    }
  }

  protected confirm(event: Event): void {
    event.preventDefault();
    const zone = this.timezone();
    const items = this.suggestions();
    if (!this.extractionSource || !zone || !items?.length || this.saving()) return;
    try {
      const proposals = items.map(({ form }, index) => {
        try {
          return commitmentPayload(form, zone);
        } catch (error) {
          throw new Error(`Suggestion ${index + 1}: ${(error as Error).message}`, { cause: error });
        }
      });
      this.save(
        this.api
          .confirmCapture(this.extractionSource, proposals)
          .pipe(map((saved) => saved.length)),
      );
    } catch (error) {
      this.showError((error as Error).message);
    }
  }

  private save(request: Observable<number>): void {
    this.saving.set(true);
    this.error.set('');
    request
      .pipe(
        takeUntilDestroyed(this.destroyRef),
        finalize(() => this.saving.set(false)),
      )
      .subscribe({
        next: (count) => this.captured.emit(count),
        error: (error: unknown) =>
          this.showError(`Could not save the commitments. ${apiErrorMessage(error)}`),
      });
  }

  private showError(message: string): void {
    this.error.set(message);
    this.focus('#capture-error');
  }

  private focus(selector: string): void {
    afterNextRender(() => this.host.nativeElement.querySelector<HTMLElement>(selector)?.focus(), {
      injector: this.injector,
    });
  }
}
