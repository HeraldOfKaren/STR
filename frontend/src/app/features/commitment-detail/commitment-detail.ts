import {
  afterNextRender,
  Component,
  computed,
  DestroyRef,
  ElementRef,
  inject,
  Injector,
  input,
  OnInit,
  output,
  signal,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { finalize, Observable } from 'rxjs';
import {
  Assessment,
  Capture,
  Commitment,
  isActive,
  statusLabel,
} from '../../core/ready-room.models';
import { apiErrorMessage, ReadyRoomApi } from '../../core/ready-room.service';
import {
  deadlineInstant,
  duration,
  intervalLabel,
  timestampLabel,
  wallTime,
} from '../../shared/format';
import { Icon } from '../../shared/icon';
import { assessmentCopy } from '../../shared/assessment-copy';
import {
  commitmentForm,
  CommitmentFields,
  CommitmentForm,
  commitmentPayload,
} from '../../shared/commitment-fields';

type Editor = 'deadline' | 'cancel' | 'obe' | 'details';

@Component({
  selector: 'app-commitment-detail',
  imports: [Icon, CommitmentFields],
  templateUrl: './commitment-detail.html',
  styleUrl: './commitment-detail.css',
})
export class CommitmentDetail implements OnInit {
  readonly id = input.required<number>();
  readonly timezone = input.required<string>();
  readonly assessment = input<Assessment>();
  readonly editable = input(false);
  readonly reassess = output<void>();
  readonly saving = signal(false);

  private readonly api = inject(ReadyRoomApi);
  private readonly destroyRef = inject(DestroyRef);
  private readonly injector = inject(Injector);
  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);
  protected readonly commitment = signal<Commitment | null>(null);
  readonly title = computed(() => this.commitment()?.title);
  protected readonly loading = signal(false);
  protected readonly loadError = signal('');
  protected readonly error = signal('');
  protected readonly feedback = signal('');
  protected readonly progress = signal(0);
  protected readonly editor = signal<Editor | null>(null);
  protected readonly deadline = signal('');
  protected readonly source = signal<Capture | null>(null);
  protected readonly loadingSource = signal(false);
  protected readonly sourceError = signal('');
  protected readonly details = signal<CommitmentForm | null>(null);
  protected readonly assessmentCopy = assessmentCopy;

  protected readonly progressOptions = [
    { value: 0, label: 'Not started' },
    { value: 25, label: 'Getting started' },
    { value: 50, label: 'About halfway' },
    { value: 75, label: 'Nearly finished' },
    { value: 100, label: 'Complete' },
  ];
  protected readonly duration = duration;
  protected readonly intervalLabel = intervalLabel;
  protected readonly timestampLabel = timestampLabel;
  protected readonly statusLabel = statusLabel;
  protected readonly isActive = isActive;
  protected readonly sourceLabel = { MANUAL: 'Manual capture', EMAIL: 'Email', NOTE: 'Note' };

  ngOnInit(): void {
    this.load();
  }

  protected load(keepDraft = false): void {
    if (this.loading()) return;
    this.loading.set(true);
    this.loadError.set('');
    this.api
      .commitment(this.id())
      .pipe(
        takeUntilDestroyed(this.destroyRef),
        finalize(() => this.loading.set(false)),
      )
      .subscribe({
        next: (item) => this.applyCommitment(item, keepDraft),
        error: (error: unknown) =>
          this.loadError.set(`Could not load the commitment. ${apiErrorMessage(error)}`),
      });
  }

  private applyCommitment(item: Commitment, keepDraft = false): void {
    const previous = this.commitment();
    if (previous && previous.capture_id !== item.capture_id) this.source.set(null);
    this.commitment.set(item);
    if (!keepDraft || (!isActive(item) && this.editor() !== 'details')) {
      this.progress.set(item.percent_complete);
      this.editor.set(null);
    }
  }

  protected loadSource(open: boolean): void {
    const id = this.commitment()?.capture_id;
    if (!open || this.source() || this.loadingSource() || id == null) return;
    this.loadingSource.set(true);
    this.sourceError.set('');
    this.api
      .source(id)
      .pipe(
        takeUntilDestroyed(this.destroyRef),
        finalize(() => this.loadingSource.set(false)),
      )
      .subscribe({
        next: (source) => {
          if (id === this.commitment()?.capture_id) this.source.set(source);
        },
        error: (error: unknown) =>
          this.sourceError.set(`Could not load the original source. ${apiErrorMessage(error)}`),
      });
  }

  protected isCustomProgress(percent: number): boolean {
    return !this.progressOptions.some(({ value }) => value === percent);
  }

  protected updateProgress(event: Event): void {
    event.preventDefault();
    if (this.progress() === this.commitment()?.percent_complete) return;
    this.save(this.api.progress(this.id(), this.progress()), 'Progress updated.');
  }

  protected showEditor(editor: Editor): void {
    this.error.set('');
    this.feedback.set('');
    this.editor.set(editor);
    if (editor === 'deadline') {
      const current = this.commitment()?.due_at;
      this.deadline.set(current ? wallTime(current, this.timezone()) : '');
    }
    if (editor === 'details') {
      const current = this.commitment();
      if (current) this.details.set(commitmentForm(current, this.timezone()));
    }
    this.focus(
      editor === 'details'
        ? '#details-editor input'
        : editor === 'deadline'
          ? '#deadline-input'
          : '#keep-commitment',
    );
  }

  protected dismissEditor(): void {
    const editor = this.editor();
    this.editor.set(null);
    this.focus(`#open-${editor}`);
  }

  protected reviseDeadline(event: Event): void {
    event.preventDefault();
    try {
      const instant = deadlineInstant(this.deadline(), this.timezone());
      this.save(this.api.reviseDeadline(this.id(), instant), 'Deadline updated.');
    } catch (error) {
      this.error.set(error instanceof Error ? error.message : 'Choose a valid date and time.');
    }
  }

  protected saveDetails(event: Event): void {
    event.preventDefault();
    const details = this.details();
    if (!this.editable() || !details) return;
    try {
      this.save(
        this.api.editCommitment(this.id(), commitmentPayload(details, this.timezone())),
        'Commitment updated.',
        true,
      );
    } catch (error) {
      this.error.set((error as Error).message);
    }
  }

  protected disposition(action: 'complete' | 'cancel' | 'obe'): void {
    const messages = {
      complete: 'Completion confirmed.',
      cancel: 'Commitment cancelled.',
      obe: 'Marked Overcome by Events.',
    };
    if (action !== 'complete' && this.editor() !== action) return;
    this.save(this.api.disposition(this.id(), action), messages[action]);
  }

  private save(request: Observable<Commitment>, message: string, editing = false): void {
    const current = this.commitment();
    if (
      !current ||
      (!editing && !isActive(current)) ||
      this.saving() ||
      this.loading() ||
      this.loadError()
    )
      return;
    this.saving.set(true);
    this.error.set('');
    this.feedback.set('');
    request
      .pipe(
        takeUntilDestroyed(this.destroyRef),
        finalize(() => this.saving.set(false)),
      )
      .subscribe({
        next: (item) => {
          this.applyCommitment(item);
          this.feedback.set(
            !editing && item.status === 'COMPLETED' ? 'Completion confirmed.' : message,
          );
          this.focus('#detail-feedback');
          this.reassess.emit();
        },
        error: (error: unknown) => {
          this.error.set(`Could not confirm the change. ${apiErrorMessage(error)}`);
          this.focus('#detail-error');
          this.load(true);
          this.reassess.emit();
        },
      });
  }

  private focus(selector: string): void {
    afterNextRender(() => this.host.nativeElement.querySelector<HTMLElement>(selector)?.focus(), {
      injector: this.injector,
    });
  }
}
