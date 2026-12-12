import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideRouter, Router } from '@angular/router';
import { App } from './app';
import { routes } from './app.routes';

describe('App', () => {
  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [App],
      providers: [provideRouter(routes), provideHttpClient(), provideHttpClientTesting()],
    }).compileComponents();
  });

  it('should create the app', () => {
    const fixture = TestBed.createComponent(App);
    const app = fixture.componentInstance;
    expect(app).toBeTruthy();
  });

  it('should retain system verification on the diagnostics route', async () => {
    const fixture = TestBed.createComponent(App);
    fixture.detectChanges();
    TestBed.inject(HttpTestingController)
      .expectOne('/api/auth/status')
      .flush({ enabled: false, authenticated: false });
    fixture.detectChanges();
    await TestBed.inject(Router).navigateByUrl('/diagnostics');
    fixture.detectChanges();

    const http = TestBed.inject(HttpTestingController);
    http.expectOne('/api/health').flush({ status: 'healthy' });
    http.expectOne('/api/counter').flush({ value: 0 });
    http.expectOne('/api/preferences').flush({ display_name: 'Maverick' });
    const version = http.match('/api/version');
    expect(version).toHaveLength(2);
    version.forEach((request) => request.flush({ version: 'abcdef123456789' }));
    http.verify();

    fixture.detectChanges();
    const compiled = fixture.nativeElement as HTMLElement;
    expect(compiled.querySelector('h1')?.textContent).toContain('STR — Deployment Verified');
    expect(compiled.querySelector('footer')?.textContent).toContain('abcdef1');
  });

  it('opens the Scan at the root and requests a new assessment after returning', async () => {
    const fixture = TestBed.createComponent(App);
    fixture.detectChanges();
    TestBed.inject(HttpTestingController)
      .expectOne('/api/auth/status')
      .flush({ enabled: false, authenticated: false });
    fixture.detectChanges();
    const router = TestBed.inject(Router);
    await router.navigateByUrl('/');
    fixture.detectChanges();
    const http = TestBed.inject(HttpTestingController);
    http.expectOne('/api/preferences').flush({ display_name: 'Maverick' });
    http.expectOne('/api/version').flush({ version: 'local' });
    http.expectOne('/api/scan').flush(null, { status: 503, statusText: 'Unavailable' });
    fixture.detectChanges();
    const compiled = fixture.nativeElement as HTMLElement;
    expect(compiled.querySelector('[aria-current=page]')?.textContent).toContain('My Scan');
    expect(compiled.querySelector('h1')?.textContent).toBe('My Scan');

    await router.navigateByUrl('/diagnostics');
    fixture.detectChanges();
    http.expectOne('/api/health').flush({ status: 'healthy' });
    http.expectOne('/api/counter').flush({ value: 0 });
    http.expectOne('/api/version').flush({ version: 'local' });
    await router.navigateByUrl('/');
    fixture.detectChanges();
    http.expectOne('/api/scan').flush(null, { status: 503, statusText: 'Unavailable' });
    http.verify();
  });
});
