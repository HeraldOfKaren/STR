import { HttpClient } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { Observable, shareReplay } from 'rxjs';
import { ApiRequestError } from './interceptors/error.interceptor';
import { Capture, Commitment, Preferences, ScanResult } from './ready-room.models';

@Injectable({ providedIn: 'root' })
export class ReadyRoomApi {
  private readonly http = inject(HttpClient);

  readonly preferences = this.http.get<Preferences>('/api/preferences').pipe(shareReplay(1));

  scan(): Observable<ScanResult> {
    return this.http.get<ScanResult>('/api/scan');
  }

  commitment(id: number): Observable<Commitment> {
    return this.http.get<Commitment>(`/api/commitments/${id}`);
  }

  source(id: number): Observable<Capture> {
    return this.http.get<Capture>(`/api/captures/${id}`);
  }

  progress(id: number, percent: number): Observable<Commitment> {
    return this.http.patch<Commitment>(`/api/commitments/${id}/progress`, {
      percent_complete: percent,
    });
  }

  reviseDeadline(id: number, deadline: string): Observable<Commitment> {
    return this.http.patch<Commitment>(`/api/commitments/${id}`, { due_at: deadline });
  }

  disposition(id: number, action: 'complete' | 'cancel' | 'obe'): Observable<Commitment> {
    return this.http.post<Commitment>(`/api/commitments/${id}/${action}`, null);
  }
}

export function apiErrorMessage(error: unknown): string {
  if (!(error instanceof ApiRequestError)) return 'An unexpected error occurred.';
  const detail: unknown = error.response.error?.detail;
  return typeof detail === 'string' ? detail : error.message;
}
