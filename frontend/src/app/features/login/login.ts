import {
  afterNextRender,
  Component,
  DestroyRef,
  ElementRef,
  inject,
  signal,
  viewChild,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { finalize } from 'rxjs';
import { AuthSession } from '../../core/auth-session';
import { apiErrorMessage } from '../../core/ready-room.service';
import { Icon } from '../../shared/icon';

@Component({
  selector: 'app-login',
  imports: [Icon],
  templateUrl: './login.html',
})
export class LoginComponent {
  protected readonly auth = inject(AuthSession);
  private readonly destroyRef = inject(DestroyRef);
  private readonly field = viewChild.required<ElementRef<HTMLInputElement>>('code');
  protected readonly submitting = signal(false);
  protected readonly error = signal('');

  constructor() {
    afterNextRender(() => this.field().nativeElement.focus());
  }

  protected submit(event: Event): void {
    event.preventDefault();
    const input = this.field().nativeElement;
    if (this.submitting() || !input.reportValidity()) return;
    this.error.set('');
    this.submitting.set(true);
    this.auth
      .login(input.value)
      .pipe(
        takeUntilDestroyed(this.destroyRef),
        finalize(() => this.submitting.set(false)),
      )
      .subscribe({
        next: () => {
          input.value = '';
        },
        error: (error: unknown) => this.error.set(apiErrorMessage(error)),
      });
  }
}
