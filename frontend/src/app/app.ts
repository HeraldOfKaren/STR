import { NgTemplateOutlet } from '@angular/common';
import { Component, computed, DestroyRef, inject, OnInit, signal, viewChild } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { ReadyRoomApi } from './core/ready-room.service';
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
  selector: 'app-root',
  templateUrl: './app.html',
  styleUrl: './app.css',
})
export class App implements OnInit {
  private readonly api = inject(ReadyRoomApi);
  private readonly infrastructure = inject(CounterService);
  private readonly destroyRef = inject(DestroyRef);
  protected readonly displayName = signal<string | null>(null);
  protected readonly version = signal<string | null>(null);
  protected readonly captureMessage = signal('');
  private readonly capture = viewChild(CapturePanel);
  protected readonly captureSaving = computed(() => this.capture()?.saving() ?? false);

  protected captured(count: number, panel: SidePanel): void {
    this.captureMessage.set(`${count} ${count === 1 ? 'commitment' : 'commitments'} captured.`);
    panel.dismiss();
    this.api.refreshWorkspace();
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
