import {
  afterNextRender,
  Component,
  ElementRef,
  inject,
  Injector,
  input,
  signal,
  viewChild,
} from '@angular/core';
import { Icon } from './icon';

@Component({
  selector: 'app-side-panel',
  imports: [Icon],
  templateUrl: './side-panel.html',
})
export class SidePanel {
  readonly title = input.required<string>();
  readonly label = input('panel');
  readonly headingId = input.required<string>();
  readonly busy = input(false);
  readonly visible = signal(false);
  private readonly dialog = viewChild.required<ElementRef<HTMLDialogElement>>('dialog');
  private readonly heading = viewChild.required<ElementRef<HTMLElement>>('heading');
  private readonly injector = inject(Injector);
  private opener: HTMLElement | null = null;

  open(event: Event): void {
    if (this.visible()) return;
    this.opener = event.currentTarget instanceof HTMLElement ? event.currentTarget : null;
    this.visible.set(true);
    const dialog = this.dialog().nativeElement;
    dialog.showModal();
    dialog.scrollTop = 0;
    afterNextRender(() => this.heading().nativeElement.focus(), { injector: this.injector });
  }

  close(event?: Event): void {
    event?.preventDefault();
    if (!this.busy()) this.dismiss();
  }

  dismiss(): void {
    this.dialog().nativeElement.close();
  }

  protected closed(): void {
    this.visible.set(false);
    const fallback = document.getElementById('main-content');
    (this.opener?.isConnected ? this.opener : fallback)?.focus();
    this.opener = null;
  }
}
