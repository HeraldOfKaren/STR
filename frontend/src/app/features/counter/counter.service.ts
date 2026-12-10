import { HttpClient } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { Observable } from 'rxjs';

import { CounterResponse, HealthResponse, VersionResponse } from './counter.model';

@Injectable({ providedIn: 'root' })
export class CounterService {
  private readonly http = inject(HttpClient);

  getCounter(): Observable<CounterResponse> {
    return this.http.get<CounterResponse>('/api/counter');
  }

  incrementCounter(): Observable<CounterResponse> {
    return this.http.post<CounterResponse>('/api/counter/increment', null);
  }

  getHealth(): Observable<HealthResponse> {
    return this.http.get<HealthResponse>('/api/health');
  }

  getVersion(): Observable<VersionResponse> {
    return this.http.get<VersionResponse>('/api/version');
  }
}
