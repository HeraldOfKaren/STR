import { Component, DestroyRef, inject, OnInit, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { finalize } from 'rxjs';

import { ApiRequestError } from '../../core/interceptors/error.interceptor';
import { CounterService } from './counter.service';

@Component({
  selector: 'app-counter',
  templateUrl: './counter.component.html',
  styleUrl: './counter.component.css',
})
export class CounterComponent implements OnInit {
  private readonly api = inject(CounterService);
  private readonly destroyRef = inject(DestroyRef);

  protected readonly counter = signal<number | null>(null);
  protected readonly loadingCounter = signal(false);
  protected readonly incrementing = signal(false);
  protected readonly counterError = signal<string | null>(null);
  protected readonly loadingHealth = signal(false);
  protected readonly backendHealthy = signal(false);
  protected readonly healthError = signal<string | null>(null);
  protected readonly version = signal<string | null | undefined>(undefined);

  ngOnInit(): void {
    this.loadHealth();
    this.loadCounter();
    this.api.getVersion().pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      next: ({ version }) => this.version.set(version),
      error: () => this.version.set(null),
    });
  }

  protected loadHealth(): void {
    if (this.loadingHealth()) return;

    this.loadingHealth.set(true);
    this.healthError.set(null);
    this.api
      .getHealth()
      .pipe(
        takeUntilDestroyed(this.destroyRef),
        finalize(() => this.loadingHealth.set(false)),
      )
      .subscribe({
        next: ({ status }) => this.backendHealthy.set(status === 'healthy'),
        error: (error: unknown) => {
          this.backendHealthy.set(false);
          this.healthError.set(this.errorMessage(error));
        },
      });
  }

  protected loadCounter(): void {
    if (this.loadingCounter() || this.incrementing()) return;

    this.loadingCounter.set(true);
    this.counterError.set(null);
    this.api
      .getCounter()
      .pipe(
        takeUntilDestroyed(this.destroyRef),
        finalize(() => this.loadingCounter.set(false)),
      )
      .subscribe({
        next: ({ value }) => this.counter.set(value),
        error: (error: unknown) => {
          this.counter.set(null);
          this.counterError.set(`Could not load the counter. ${this.errorMessage(error)}`);
        },
      });
  }

  protected incrementCounter(): void {
    if (this.counter() === null || this.loadingCounter() || this.incrementing()) return;

    this.incrementing.set(true);
    this.api
      .incrementCounter()
      .pipe(
        takeUntilDestroyed(this.destroyRef),
        finalize(() => this.incrementing.set(false)),
      )
      .subscribe({
        next: ({ value }) => this.counter.set(value),
        error: (error: unknown) => {
          this.counter.set(null);
          this.counterError.set(
            `${this.errorMessage(error)} Refresh the counter to check whether the increment was saved.`,
          );
        },
      });
  }

  private errorMessage(error: unknown): string {
    return error instanceof ApiRequestError ? error.message : 'An unexpected error occurred.';
  }
}
