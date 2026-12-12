import { Component, computed, DestroyRef, inject, OnInit, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { finalize } from 'rxjs';
import { AuthSession } from './core/auth-session';
import { apiErrorMessage } from './core/ready-room.service';
import { LoginComponent } from './features/login/login';
import { ReadyRoomShell } from './ready-room-shell';

@Component({
  selector: 'app-root',
  imports: [ReadyRoomShell, LoginComponent],
  template: `
    @if (canEnter()) {
      <app-ready-room-shell />
    } @else if (auth.status()?.enabled) {
      <app-login />
    } @else {
      <main class="access-check">
        <section class="access-panel" aria-labelledby="access-heading">
          <h1 id="access-heading">Ready Room</h1>
          @if (error()) {
            <p class="feedback error" role="alert">{{ error() }}</p>
            <button class="button primary" type="button" (click)="check()">Try again</button>
          } @else {
            <p class="muted" role="status">Checking access…</p>
          }
        </section>
      </main>
    }
  `,
})
export class App implements OnInit {
  protected readonly auth = inject(AuthSession);
  private readonly destroyRef = inject(DestroyRef);
  private readonly checking = signal(false);
  protected readonly error = signal('');
  protected readonly canEnter = computed(() => {
    const status = this.auth.status();
    return status?.enabled === false || status?.authenticated === true;
  });

  ngOnInit(): void {
    this.check();
  }

  protected check(): void {
    if (this.checking()) return;
    this.error.set('');
    this.checking.set(true);
    this.auth
      .check()
      .pipe(
        takeUntilDestroyed(this.destroyRef),
        finalize(() => this.checking.set(false)),
      )
      .subscribe({
        error: (error: unknown) =>
          this.error.set(`Could not check access. ${apiErrorMessage(error)}`),
      });
  }
}
