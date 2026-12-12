import { NgTemplateOutlet } from '@angular/common';
import { Component, computed, DestroyRef, inject, OnInit, signal, viewChild } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { finalize } from 'rxjs';
import { AuthSession } from './core/auth-session';
import { apiErrorMessage, ReadyRoomApi } from './core/ready-room.service';
import { CounterService } from './features/counter/counter.service';
import { CapturePanel } from './features/capture/capture';
import { Icon } from './shared/icon';
import { SidePanel } from './shared/side-panel';

@Component({
  imports: [
    RouterLink,
    RouterLinkActive,
    RouterOutlet,
    Icon,
    NgTemplateOutlet,
    SidePanel,
    CapturePanel,
  ],
  selector: 'app-ready-room-shell',
  providers: [ReadyRoomApi],
  templateUrl: './ready-room-shell.html',
  styleUrl: './ready-room-shell.css',
})
export class ReadyRoomShell implements OnInit {
  protected readonly auth = inject(AuthSession);
  private readonly api = inject(ReadyRoomApi);
  private readonly infrastructure = inject(CounterService);
  private readonly destroyRef = inject(DestroyRef);
  protected readonly displayName = signal<string | null>(null);
  protected readonly version = signal<string | null>(null);
  protected readonly captureMessage = signal('');
  protected readonly signingOut = signal(false);
  protected readonly signOutError = signal('');
  private readonly capture = viewChild(CapturePanel);
  protected readonly captureSaving = computed(() => this.capture()?.saving() ?? false);

  protected captured(count: number, panel: SidePanel): void {
    this.captureMessage.set(`${count} ${count === 1 ? 'commitment' : 'commitments'} captured.`);
    panel.dismiss();
    this.api.refreshWorkspace();
  }

  protected signOut(): void {
    if (this.signingOut()) return;
    this.signOutError.set('');
    this.signingOut.set(true);
    this.auth
      .logout()
      .pipe(
        takeUntilDestroyed(this.destroyRef),
        finalize(() => this.signingOut.set(false)),
      )
      .subscribe({
        error: (error: unknown) =>
          this.signOutError.set(`Could not sign out. ${apiErrorMessage(error)}`),
      });
  }

  ngOnInit(): void {
    this.api.preferences.pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      next: ({ display_name }) => this.displayName.set(display_name),
      error: () => this.displayName.set(null),
    });
    this.infrastructure
      .getVersion()
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: ({ version }) => this.version.set(version.slice(0, 7)),
        error: () => this.version.set(null),
      });
  }
}
