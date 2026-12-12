import { HttpClient } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { BehaviorSubject, Observable, of, shareReplay, Subject, switchMap, tap } from 'rxjs';
import { ApiRequestError } from './interceptors/error.interceptor';
import {
  Capture,
  CaptureSource,
  Commitment,
  CommitmentDraft,
  Extraction,
  Preferences,
  Recurrence,
  RecurrenceDraft,
  ScanResult,
} from './ready-room.models';

@Injectable({ providedIn: 'root' })
export class ReadyRoomApi {
  private readonly http = inject(HttpClient);

  private readonly savedPreferences = new BehaviorSubject<Preferences | null>(null);
  private readonly changes = new Subject<void>();
  private demoResetAnchor: string | null = null;
  readonly changed = this.changes.asObservable();
  readonly preferences = this.savedPreferences.pipe(
    switchMap((saved) => (saved ? of(saved) : this.http.get<Preferences>('/api/preferences'))),
    shareReplay({ bufferSize: 1, refCount: true }),
  );

  refreshWorkspace(): void {
    this.changes.next();
  }

  updatePreferences(data: Preferences): Observable<Preferences> {
    return this.http.patch<Preferences>('/api/preferences', data).pipe(
      tap((saved) => {
        this.savedPreferences.next(saved);
        this.refreshWorkspace();
      }),
    );
  }

  scan(): Observable<ScanResult> {
    return this.http.get<ScanResult>('/api/scan');
  }

  commitment(id: number): Observable<Commitment> {
    return this.http.get<Commitment>(`/api/commitments/${id}`);
  }

  commitments(params: Record<string, string>): Observable<Commitment[]> {
    return this.http.get<Commitment[]>('/api/commitments', { params });
  }

  createCommitment(data: CommitmentDraft): Observable<Commitment> {
    return this.http.post<Commitment>('/api/commitments', data);
  }

  editCommitment(id: number, data: Partial<CommitmentDraft>): Observable<Commitment> {
    return this.http.patch<Commitment>(`/api/commitments/${id}`, data);
  }

  captureCapabilities(): Observable<{ available: boolean }> {
    return this.http.get<{ available: boolean }>('/api/capture/capabilities');
  }

  demoCapabilities(): Observable<{ reset_enabled: boolean }> {
    return this.http.get<{ reset_enabled: boolean }>('/api/demo/capabilities');
  }

  resetDemo(): Observable<{
    anchor_date: string;
    commitments: number;
    recurrences: number;
    captures: number;
  }> {
    return this.http
      .post<{
        anchor_date: string;
        commitments: number;
        recurrences: number;
        captures: number;
      }>('/api/demo/reset', { confirmation: 'reset-demo-data' })
      .pipe(
        tap(({ anchor_date }) => {
          this.demoResetAnchor = anchor_date;
          this.refreshWorkspace();
        }),
      );
  }

  consumeDemoResetAnchor(): string | null {
    const anchor = this.demoResetAnchor;
    this.demoResetAnchor = null;
    return anchor;
  }

  extract(source: CaptureSource): Observable<Extraction> {
    return this.http.post<Extraction>('/api/capture/extract', source);
  }

  confirmCapture(source: CaptureSource, proposals: CommitmentDraft[]): Observable<Commitment[]> {
    return this.http.post<Commitment[]>('/api/capture/confirm', { ...source, proposals });
  }

  recurrences(): Observable<Recurrence[]> {
    return this.http.get<Recurrence[]>('/api/recurrences');
  }

  createRecurrence(data: RecurrenceDraft): Observable<Recurrence> {
    return this.http.post<Recurrence>('/api/recurrences', data);
  }

  editRecurrence(id: number, data: Partial<RecurrenceDraft>): Observable<Recurrence> {
    return this.http.patch<Recurrence>(`/api/recurrences/${id}`, data);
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
    return this.editCommitment(id, { due_at: deadline });
  }

  disposition(id: number, action: 'complete' | 'cancel' | 'obe'): Observable<Commitment> {
    return this.http.post<Commitment>(`/api/commitments/${id}/${action}`, null);
  }
}

export function apiErrorMessage(error: unknown): string {
  if (!(error instanceof ApiRequestError)) return 'An unexpected error occurred.';
  const detail: unknown = error.response.error?.detail;
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail)) {
    const messages = detail
      .map((issue: { loc?: unknown[]; msg?: string }) => {
        const field = issue.loc?.at(-1);
        return issue.msg
          ? [
              typeof field === 'string' && field !== 'body' ? field.replaceAll('_', ' ') : '',
              issue.msg,
            ]
              .filter(Boolean)
              .join(' — ')
          : '';
      })
      .filter(Boolean);
    if (messages.length) return messages.join(' ');
  }
  return error.message;
}
