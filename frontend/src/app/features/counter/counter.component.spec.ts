import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';

import { apiErrorInterceptor } from '../../core/interceptors/error.interceptor';
import { CounterComponent } from './counter.component';

describe('CounterComponent', () => {
  let fixture: ComponentFixture<CounterComponent>;
  let view: HTMLElement;
  let http: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      imports: [CounterComponent],
      providers: [
        provideHttpClient(withInterceptors([apiErrorInterceptor])),
        provideHttpClientTesting(),
      ],
    });
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(CounterComponent);
    view = fixture.nativeElement as HTMLElement;
    fixture.detectChanges();
    http.expectOne('/api/version').flush({ version: '1234567890abcdef1234567890abcdef12345678' });
  });

  afterEach(() => http.verify());

  function button(label: string): HTMLButtonElement {
    const match = Array.from(view.querySelectorAll('button')).find(
      (element) => element.textContent?.trim() === label,
    );
    if (!match) throw new Error(`Missing button: ${label}`);
    return match;
  }

  function finishLoading(value = 0): void {
    http.expectOne('/api/health').flush({ status: 'healthy' });
    http.expectOne('/api/counter').flush({ value });
    fixture.detectChanges();
  }

  it('shows loading and disables increment until the initial value arrives', () => {
    expect(view.textContent).toContain('Checking…');
    expect(view.textContent).toContain('Loading counter…');
    expect(button('Increment Counter').disabled).toBe(true);

    finishLoading(12);
    expect(view.querySelector('.health-status')?.textContent?.trim()).toBe('Healthy');
    expect(view.querySelector('output')?.textContent?.trim()).toBe('12');
    expect(view.textContent).not.toContain('Loading counter…');
    expect(button('Increment Counter').disabled).toBe(false);
  });

  it('shows a short build version and exposes the full SHA in the footer', () => {
    finishLoading();
    const build = view.querySelector('footer code');
    expect(build?.textContent?.trim()).toBe('1234567');
    expect(build?.getAttribute('title')).toBe('1234567890abcdef1234567890abcdef12345678');
  });

  it('disables increment while saving and displays the value returned by the server', () => {
    finishLoading(4);
    button('Increment Counter').click();
    fixture.detectChanges();
    expect(button('Increment Counter').disabled).toBe(true);
    expect(view.textContent).toContain('Saving increment…');
    expect(view.querySelector('output')?.textContent?.trim()).toBe('4');

    http.expectOne({ method: 'POST', url: '/api/counter/increment' }).flush({ value: 9 });
    fixture.detectChanges();
    expect(view.querySelector('output')?.textContent?.trim()).toBe('9');
    expect(button('Increment Counter').disabled).toBe(false);
  });

  it('keeps increment disabled after initial failure and retries with a GET', () => {
    http.expectOne('/api/health').flush({ status: 'healthy' });
    http.expectOne('/api/counter').flush(null, { status: 500, statusText: 'Server Error' });
    fixture.detectChanges();
    expect(view.querySelector('[role="alert"]')?.textContent).toContain('HTTP 500');
    expect(button('Increment Counter').disabled).toBe(true);

    button('Refresh counter').click();
    http.expectOne({ method: 'GET', url: '/api/counter' }).flush({ value: 2 });
    fixture.detectChanges();
    expect(view.querySelector('[role="alert"]')).toBeNull();
    expect(view.querySelector('output')?.textContent?.trim()).toBe('2');
    expect(button('Increment Counter').disabled).toBe(false);
  });

  it('reconciles a failed increment with a fresh GET and never repeats the POST', () => {
    finishLoading(3);
    button('Increment Counter').click();
    http
      .expectOne({ method: 'POST', url: '/api/counter/increment' })
      .error(new ProgressEvent('error'));
    fixture.detectChanges();
    expect(view.querySelector('[role="alert"]')?.textContent).toContain(
      'backend could not be reached',
    );
    expect(view.querySelector('output')?.textContent?.trim()).toBe('—');
    expect(button('Increment Counter').disabled).toBe(true);
    http.expectNone('/api/counter/increment');

    button('Refresh counter').click();
    http.expectOne({ method: 'GET', url: '/api/counter' }).flush({ value: 4 });
    http.expectNone('/api/counter/increment');
    fixture.detectChanges();
    expect(view.querySelector('output')?.textContent?.trim()).toBe('4');
    expect(button('Increment Counter').disabled).toBe(false);
  });

  it('reports an unavailable health check and allows it to be retried separately', () => {
    http.expectOne('/api/health').error(new ProgressEvent('error'));
    http.expectOne('/api/counter').flush({ value: 2 });
    fixture.detectChanges();
    expect(view.querySelector('.health-status')?.textContent?.trim()).toBe('Unavailable');
    expect(button('Increment Counter').disabled).toBe(false);

    button('Retry health check').click();
    http.expectOne({ method: 'GET', url: '/api/health' }).flush({ status: 'healthy' });
    fixture.detectChanges();
    expect(view.querySelector('.health-status')?.textContent?.trim()).toBe('Healthy');
  });
});
