import { HttpClient } from '@angular/common/http';
import { inject, Injectable, signal } from '@angular/core';
import { map, Observable, tap } from 'rxjs';

interface AuthStatus {
  enabled: boolean;
  authenticated: boolean;
}

@Injectable({ providedIn: 'root' })
export class AuthSession {
  private readonly http = inject(HttpClient);
  private readonly current = signal<AuthStatus | null>(null);
  private readonly expiry = signal(false);
  readonly status = this.current.asReadonly();
  readonly expired = this.expiry.asReadonly();

  check() {
    return this.request(this.http.get<AuthStatus>('/api/auth/status'));
  }

  login(access_code: string) {
    return this.request(this.http.post<AuthStatus>('/api/auth/login', { access_code }));
  }

  logout() {
    return this.request(this.http.post<AuthStatus>('/api/auth/logout', null));
  }

  expire(): void {
    if (this.current()?.enabled && this.current()?.authenticated) {
      this.expiry.set(true);
      this.current.set({ enabled: true, authenticated: false });
    }
  }

  private request(response: Observable<unknown>): Observable<AuthStatus> {
    return response.pipe(
      map((value) => {
        const status = value as Partial<AuthStatus> | null;
        if (typeof status?.enabled !== 'boolean' || typeof status.authenticated !== 'boolean') {
          throw new Error('Ready Room returned an invalid authentication status.');
        }
        return { enabled: status.enabled, authenticated: status.authenticated };
      }),
      tap((status) => {
        this.expiry.set(false);
        this.current.set(status);
      }),
    );
  }
}
