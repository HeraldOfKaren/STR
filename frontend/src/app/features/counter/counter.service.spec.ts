import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';

import { ApiRequestError, apiErrorInterceptor } from '../../core/interceptors/error.interceptor';
import { CounterResponse, HealthResponse, VersionResponse } from './counter.model';
import { CounterService } from './counter.service';

describe('CounterService', () => {
  let service: CounterService;
  let http: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(withInterceptors([apiErrorInterceptor])),
        provideHttpClientTesting(),
      ],
    });
    service = TestBed.inject(CounterService);
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => http.verify());

  it('gets the typed counter response through a relative API URL', () => {
    let result: CounterResponse | undefined;
    service.getCounter().subscribe((response) => (result = response));
    http.expectOne({ method: 'GET', url: '/api/counter' }).flush({ value: 0 });
    expect(result).toEqual({ value: 0 });
  });

  it('posts an increment and returns the resulting value', () => {
    let result: CounterResponse | undefined;
    service.incrementCounter().subscribe((response) => (result = response));
    const request = http.expectOne({ method: 'POST', url: '/api/counter/increment' });
    expect(request.request.body).toBeNull();
    request.flush({ value: 7 });
    expect(result).toEqual({ value: 7 });
  });

  it('gets the typed backend health response', () => {
    let result: HealthResponse | undefined;
    service.getHealth().subscribe((response) => (result = response));
    http.expectOne({ method: 'GET', url: '/api/health' }).flush({ status: 'healthy' });
    expect(result).toEqual({ status: 'healthy' });
  });

  it('gets build metadata from the same origin', () => {
    let result: VersionResponse | undefined;
    service.getVersion().subscribe((response) => (result = response));
    const version = '1234567890abcdef1234567890abcdef12345678';
    http.expectOne({ method: 'GET', url: '/api/version' }).flush({ version });
    expect(result).toEqual({ version });
  });

  it('preserves the HTTP error response for callers', () => {
    let failure: ApiRequestError | undefined;
    service.getCounter().subscribe({ error: (error: ApiRequestError) => (failure = error) });
    const body = { detail: 'Database unavailable' };
    http.expectOne('/api/counter').flush(body, { status: 503, statusText: 'Service Unavailable' });
    expect(failure).toBeInstanceOf(ApiRequestError);
    expect(failure?.message).toContain('HTTP 503');
    expect(failure?.response.status).toBe(503);
    expect(failure?.response.error).toEqual(body);
  });

  it('distinguishes network failures and does not retry an increment', () => {
    let failure: ApiRequestError | undefined;
    service.incrementCounter().subscribe({ error: (error: ApiRequestError) => (failure = error) });
    http.expectOne('/api/counter/increment').error(new ProgressEvent('error'));
    expect(failure?.response.status).toBe(0);
    expect(failure?.message).toBe('The backend could not be reached.');
    http.expectNone('/api/counter/increment');
  });
});
