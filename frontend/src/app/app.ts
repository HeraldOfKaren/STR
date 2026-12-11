import { NgTemplateOutlet } from '@angular/common';
import { Component, DestroyRef, inject, OnInit, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { ReadyRoomApi } from './core/ready-room.service';
import { CounterService } from './features/counter/counter.service';
import { Icon } from './shared/icon';

@Component({
  imports: [RouterLink, RouterLinkActive, RouterOutlet, Icon, NgTemplateOutlet],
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
