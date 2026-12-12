import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter, Router } from '@angular/router';
import { App } from '../../app';
import { routes } from '../../app.routes';
import { apiErrorInterceptor } from '../../core/interceptors/error.interceptor';
import { sessionInterceptor } from '../../core/interceptors/session.interceptor';

describe('Ready Room access', () => {
  let fixture: ComponentFixture<App>;
  let http: HttpTestingController;
  let page: HTMLElement;

  beforeEach(async () => {
    TestBed.configureTestingModule({
      imports: [App],
      providers: [
        provideRouter(routes),
        provideHttpClient(withInterceptors([apiErrorInterceptor, sessionInterceptor])),
        provideHttpClientTesting(),
      ],
    });
    fixture = TestBed.createComponent(App);
    http = TestBed.inject(HttpTestingController);
    page = fixture.nativeElement;
    fixture.detectChanges();
    await TestBed.inject(Router).navigateByUrl('/commitments');
    fixture.detectChanges();
  });

  afterEach(() => http.verify());

  function status(authenticated = false): void {
    http.expectOne('/api/auth/status').flush({ enabled: true, authenticated });
    fixture.detectChanges();
  }

  function inventory(version = 'local'): void {
    fixture.detectChanges();
    http
      .expectOne('/api/preferences')
      .flush({ display_name: 'Maverick', timezone: 'America/Denver' });
    http.expectOne('/api/version').flush({ version });
    http.expectOne('/api/commitments').flush([]);
    fixture.detectChanges();
  }

  function enter(): HTMLInputElement {
    const input = page.querySelector<HTMLInputElement>('input[type=password]')!;
    input.value = 'test-only-user-input';
    page.querySelector('form')!.dispatchEvent(new Event('submit', { cancelable: true }));
    fixture.detectChanges();
    return input;
  }

  it('waits for status before loading any protected data and preserves the requested route', () => {
    expect(page.textContent).toContain('Checking access');
    http.expectNone('/api/preferences');
    http.expectNone('/api/commitments');
    status();
    expect(page.querySelector('app-ready-room-shell')).toBeNull();
    expect(document.activeElement?.id).toBe('access-code');
    const input = enter();
    const login = http.expectOne({ method: 'POST', url: '/api/auth/login' });
    expect(login.request.body).toEqual({ access_code: 'test-only-user-input' });
    expect(page.textContent).toContain('Signing in');
    login.flush({ enabled: true, authenticated: true });
    inventory();
    expect(input.value).toBe('');
    expect(page.querySelector('h1')?.textContent).toBe('All Commitments');
  });

  it('shows invalid-code and rate-limit messages without treating login as session expiry', () => {
    status();
    enter();
    http
      .expectOne('/api/auth/login')
      .flush({ detail: 'Invalid access code.' }, { status: 401, statusText: 'Unauthorized' });
    fixture.detectChanges();
    expect(page.querySelector('[role=alert]')?.textContent).toContain('Invalid access code.');
    expect(page.textContent).not.toContain('session expired');
    enter();
    http
      .expectOne('/api/auth/login')
      .flush(
        { detail: 'Too many sign-in attempts.' },
        { status: 429, statusText: 'Too many requests' },
      );
    fixture.detectChanges();
    expect(page.querySelector('[role=alert]')?.textContent).toContain('Too many sign-in attempts.');
  });

  it('provides a retry state if the initial access request cannot reach the server', () => {
    http.expectOne('/api/auth/status').error(new ProgressEvent('error'));
    fixture.detectChanges();
    expect(page.querySelector('[role=alert]')?.textContent).toContain('could not be reached');
    http.expectNone('/api/preferences');
    page.querySelector('button')!.click();
    status();
    expect(page.querySelector('input[type=password]')).toBeTruthy();
  });

  it('removes the shell and discards protected state after a protected 401 without retrying', () => {
    status(true);
    inventory();
    const capture = page.querySelector<HTMLButtonElement>('.capture-button')!;
    for (const dialog of page.querySelectorAll('dialog')) {
      dialog.showModal = () => {
        dialog.open = true;
      };
    }
    capture.click();
    fixture.detectChanges();
    http
      .expectOne('/api/capture/capabilities')
      .flush(null, { status: 401, statusText: 'Unauthorized' });
    fixture.detectChanges();
    http.expectNone('/api/capture/capabilities');
    expect(page.querySelector('dialog')).toBeNull();
    expect(page.textContent).toContain('Your session expired');
    enter();
    http.expectOne('/api/auth/login').flush({ enabled: true, authenticated: true });
    inventory();
    expect(page.querySelector('h1')?.textContent).toBe('All Commitments');
    expect(page.textContent).not.toContain('Your session expired');
  });

  it('keeps the shell visible when logout fails and removes it after successful logout', () => {
    status(true);
    inventory();
    const signOut = page.querySelector<HTMLButtonElement>('.sign-out')!;
    signOut.click();
    http.expectOne('/api/auth/logout').error(new ProgressEvent('error'));
    fixture.detectChanges();
    expect(page.querySelector('[role=alert]')?.textContent).toContain('Could not sign out');
    expect(page.querySelector('app-ready-room-shell')).toBeTruthy();
    signOut.click();
    http.expectOne('/api/auth/logout').flush({ enabled: true, authenticated: false });
    fixture.detectChanges();
    expect(page.querySelector('app-ready-room-shell')).toBeNull();
    expect(page.querySelector('input[type=password]')).toBeTruthy();
  });
});
