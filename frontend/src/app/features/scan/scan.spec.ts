import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { apiErrorInterceptor } from '../../core/interceptors/error.interceptor';
import { Assessment, Commitment, Preferences, ScanResult } from '../../core/ready-room.models';
import { ScanComponent } from './scan';
import { ReadyRoomApi } from '../../core/ready-room.service';

const preferences: Preferences = {
  display_name: 'Maverick',
  timezone: 'America/Denver',
  workday_start: '08:00:00',
  workday_end: '17:00:00',
  working_days: [0, 1, 2, 3, 4],
  capacity_reserve_percent: 20,
};

function item(id: number, fields: Partial<Assessment> = {}): Assessment {
  return {
    commitment_id: id,
    title: `Commitment ${id}`,
    commitment_type: 'FLEXIBLE',
    importance: 'NORMAL',
    status: 'OPEN',
    percent_complete: 0,
    classification: 'NEEDS_ATTENTION',
    explanation: 'The current estimate calls for work to begin or continue today.',
    start_at: null,
    end_at: null,
    due_at: '2026-12-07T22:00:00Z',
    attention_date: '2026-12-07',
    recovery_start_date: null,
    remaining_effort_minutes: 75,
    allocated_minutes: 75,
    unallocated_minutes: 0,
    ongoing: false,
    ...fields,
  };
}

function result(assessments: Assessment[], shortfall = 0): ScanResult {
  const counts: ScanResult['counts'] = {
    AT_RISK: 0,
    NEEDS_ATTENTION: 0,
    SCHEDULED: 0,
    ON_HORIZON: 0,
    OVERDUE: 0,
    MISSED: 0,
    REVIEW: 0,
    UNDATED: 0,
    OUTSIDE_HORIZON: 0,
    COMPLETED: 0,
    CANCELLED: 0,
    OBE: 0,
  };
  assessments.forEach(({ classification }) => counts[classification]++);
  return {
    as_of: '2026-12-07T15:00:00Z',
    timezone: preferences.timezone,
    horizon_start: '2026-12-07',
    horizon_end: '2027-01-05',
    capacity_reserve_percent: 20,
    assessments,
    counts,
    high_priority_overdue_ids: assessments
      .filter((a) => a.classification === 'OVERDUE' && a.importance === 'HIGH')
      .map((a) => a.commitment_id),
    daily_capacity: [],
    totals: {
      working_minutes: 650,
      fixed_occupied_minutes: 30,
      reserve_minutes: 120,
      available_capacity_minutes: 500,
      allocated_flexible_minutes: 400,
      unallocated_capacity_minutes: 100,
      overdue_workload_minutes: 0,
      overdue_recovery_minutes: 0,
      overdue_shortfall_minutes: 0,
      undated_workload_minutes: 0,
      outside_horizon_workload_minutes: 0,
      dated_shortfall_minutes: shortfall,
      estimated_shortfall_minutes: shortfall,
    },
  };
}

function commitment(fields: Partial<Commitment> = {}): Commitment {
  return {
    id: 1,
    title: 'Commitment 1',
    description: 'Check the fictional office records.',
    commitment_type: 'FLEXIBLE',
    start_at: null,
    end_at: null,
    due_at: '2026-12-07T22:00:00Z',
    estimated_effort_minutes: 120,
    importance: 'NORMAL',
    capture_id: 3,
    status: 'IN_PROGRESS',
    percent_complete: 35,
    progress_updated_at: null,
    last_user_update_at: null,
    recurrence_id: null,
    occurrence_date: null,
    created_at: '2026-12-01T15:00:00Z',
    updated_at: '2026-12-01T15:00:00Z',
    completed_at: null,
    remaining_effort_minutes: 78,
    ...fields,
  };
}

describe('Ready Room Scan', () => {
  let fixture: ComponentFixture<ScanComponent>;
  let http: HttpTestingController;
  let page: HTMLElement;

  beforeEach(() => {
    TestBed.configureTestingModule({
      imports: [ScanComponent],
      providers: [
        provideHttpClient(withInterceptors([apiErrorInterceptor])),
        provideHttpClientTesting(),
        provideRouter([]),
      ],
    });
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(ScanComponent);
    page = fixture.nativeElement;
    fixture.detectChanges();
    // jsdom exposes the dialog element but leaves the native modal methods to browsers.
    const dialog = page.querySelector('dialog')!;
    dialog.showModal = () => {
      dialog.open = true;
    };
    dialog.close = () => {
      dialog.open = false;
      dialog.dispatchEvent(new Event('close'));
    };
  });

  afterEach(() => http.verify());

  function load(assessments: Assessment[], shortfall = 0): void {
    http.expectOne({ method: 'GET', url: '/api/preferences' }).flush(preferences);
    http.expectOne({ method: 'GET', url: '/api/scan' }).flush(result(assessments, shortfall));
    fixture.detectChanges();
  }

  function click(label: string, parent: ParentNode = page): HTMLButtonElement {
    const button = [...parent.querySelectorAll('button')].find(
      (el) => (el.getAttribute('aria-label') ?? el.textContent?.trim()) === label,
    );
    expect(button, label).toBeDefined();
    button!.click();
    fixture.detectChanges();
    return button!;
  }

  function openDetail(fields: Partial<Commitment> = {}): HTMLDialogElement {
    click('Review Commitment 1');
    http.expectOne('/api/commitments/1').flush(commitment(fields));
    fixture.detectChanges();
    return page.querySelector('dialog')!;
  }

  it('loads the typed API on entry, displays a local greeting, and handles an empty assessment', () => {
    expect(page.textContent).toContain('Loading your commitments');
    expect(page.textContent).not.toContain('no outstanding commitments');
    load([]);
    expect(page.querySelector('h1')?.textContent).toBe('Good morning, Maverick.');
    expect(page.querySelector('time')?.textContent).toContain('Monday, December 7, 2026');
    expect(page.textContent).toContain('You have no outstanding commitments.');
  });

  it('orders sections and limits emphasized work while preserving access to quieter items', () => {
    const fixed = {
      commitment_type: 'FIXED',
      classification: 'SCHEDULED',
      due_at: null,
      attention_date: null,
      remaining_effort_minutes: null,
    } as const;
    load(
      [
        item(1, { classification: 'OVERDUE', importance: 'HIGH' }),
        item(2, {
          classification: 'AT_RISK',
          unallocated_minutes: 72,
          explanation: 'Estimated 72-minute shortfall.',
        }),
        item(3),
        item(4),
        item(5),
        item(6, { ...fixed, start_at: '2026-12-07T18:00:00Z', end_at: '2026-12-07T19:00:00Z' }),
        item(7, { ...fixed, start_at: '2026-12-07T16:00:00Z', end_at: '2026-12-07T17:00:00Z' }),
        item(8, {
          classification: 'ON_HORIZON',
          attention_date: '2026-12-08',
          due_at: '2026-12-09T22:00:00Z',
        }),
        item(9, { classification: 'MISSED', commitment_type: 'FIXED' }),
        item(10, {
          classification: 'REVIEW',
          due_at: null,
          explanation: 'No deadline is specified.',
        }),
        item(11, { classification: 'OUTSIDE_HORIZON' }),
      ],
      72,
    );
    expect(
      [...page.querySelectorAll('section > h2, .callout h2')].map((el) => el.textContent?.trim()),
    ).toEqual([
      'Workload conflict',
      'Needs attention',
      'Today',
      'On the horizon',
      'Reconcile outstanding work',
      'Worth checking',
    ]);
    const attention = page.querySelector('[aria-labelledby=attention-title]')!;
    expect([...attention.querySelectorAll('h3')].map((el) => el.textContent)).toEqual([
      'Commitment 1',
      'Commitment 3',
      'Commitment 4',
    ]);
    click('Show 1 more needing attention');
    expect(attention.textContent).toContain('Commitment 5');
    const today = page.querySelector('[aria-labelledby=today-title]')!;
    expect(
      [...today.querySelectorAll('.title-button')].map((el) => el.textContent?.trim()),
    ).toEqual(['Commitment 7', 'Commitment 6']);
    expect(today.textContent).toContain('3 flexible commitments to work on today');
    expect(page.textContent).toContain('Start by tomorrow');
    expect(page.textContent).toContain('Due Wednesday');
    expect(page.textContent).toContain('1 outside the 30-day assessment window');
    expect(page.textContent).toContain('No deadline is specified.');

    const trigger = click('Review workload');
    const dialog = page.querySelector('dialog')!;
    expect(dialog.open).toBe(true);
    expect(dialog.textContent).not.toContain('Available capacity in the Scan horizon');
    expect(dialog.textContent).toContain('Fits before deadline');
    expect(dialog.textContent).toContain('1 hr 12 min');
    expect(dialog.textContent).toContain('Estimated shortfall');
    const link = dialog.querySelector<HTMLAnchorElement>('a')!;
    expect(link.getAttribute('href')).toContain('review=workload');
    expect(link.getAttribute('href')).toContain('to_at=2026-12-07T22:00:00Z');
    dialog.dispatchEvent(new Event('cancel', { cancelable: true }));
    fixture.detectChanges();
    expect(dialog.open).toBe(false);
    expect(document.activeElement).toBe(trigger);
    click('Review commitments');
    expect(dialog.textContent).toContain('Missed appointment');
    expect(dialog.textContent).toContain('Past deadline');
  });

  it('keeps a useful last assessment while refreshing or recovering from an API error', () => {
    load([item(1)]);
    click('Refresh Scan');
    expect(page.textContent).toContain('Commitment 1');
    expect(page.textContent).toContain('Refreshing');
    http
      .expectOne('/api/scan')
      .flush({ detail: 'Database unavailable.' }, { status: 503, statusText: 'Unavailable' });
    fixture.detectChanges();
    expect(page.querySelector('[role=alert]')?.textContent).toContain(
      'Showing the last available assessment',
    );
    expect(page.textContent).toContain('Commitment 1');
    click('Try again');
    http.expectOne('/api/scan').flush(result([]));
    fixture.detectChanges();
    expect(page.textContent).not.toContain('Commitment 1');
    expect(page.querySelector('[role=alert]')).toBeNull();
  });

  it('shows confirmed progress and retrieves original context only when expanded', () => {
    load([item(1, { status: 'IN_PROGRESS', percent_complete: 35 })]);
    const dialog = openDetail();
    expect(dialog.textContent).toContain('Check the fictional office records.');
    expect(dialog.querySelector('select')?.value).toBe('35');
    expect(dialog.textContent).toContain('1 hr 18 min');
    http.expectNone('/api/captures/3');
    const details = dialog.querySelector('details')!;
    details.open = true;
    details.dispatchEvent(new Event('toggle'));
    http.expectOne('/api/captures/3').flush({
      id: 3,
      source_type: 'EMAIL',
      source_text: 'Original fictional email.',
      created_at: '2026-12-07T15:00:00Z',
    });
    fixture.detectChanges();
    expect(dialog.textContent).toContain('Original fictional email.');
    const select = dialog.querySelector('select')!;
    select.value = '50';
    select.dispatchEvent(new Event('change'));
    fixture.detectChanges();
    click('Save progress', dialog);
    const update = http.expectOne({ method: 'PATCH', url: '/api/commitments/1/progress' });
    expect(update.request.body).toEqual({ percent_complete: 50 });
    update.flush(commitment({ percent_complete: 50, remaining_effort_minutes: 60 }));
    http
      .expectOne('/api/scan')
      .flush(result([item(1, { percent_complete: 50, status: 'IN_PROGRESS' })]));
    fixture.detectChanges();
    expect(dialog.textContent).toContain('Progress updated.');
    expect(dialog.querySelector('select')?.value).toBe('50');
  });

  it('completes without confirmation and removes the active item on reassessment', () => {
    load([item(1)]);
    const dialog = openDetail();
    click('Mark complete', dialog);
    http
      .expectOne({ method: 'POST', url: '/api/commitments/1/complete' })
      .flush(
        commitment({ status: 'COMPLETED', percent_complete: 100, remaining_effort_minutes: 0 }),
      );
    http
      .expectOne('/api/scan')
      .flush(result([item(1, { status: 'COMPLETED', classification: 'COMPLETED' })]));
    fixture.detectChanges();
    expect(dialog.textContent).toContain('Completion confirmed.');
    expect(page.querySelector('section[aria-labelledby=attention-title]')).toBeNull();
  });

  for (const action of ['obe', 'cancel'] as const) {
    it(`requires explicit confirmation before applying ${action}`, () => {
      load([item(1)]);
      const dialog = openDetail();
      const label = action === 'obe' ? 'No longer relevant (OBE)' : 'Cancel commitment';
      click(label, dialog);
      http.expectNone(`/api/commitments/1/${action}`);
      click('Keep commitment', dialog);
      http.expectNone(`/api/commitments/1/${action}`);
      click(label, dialog);
      click(action === 'obe' ? 'Confirm OBE' : 'Confirm cancellation', dialog);
      const status = action === 'obe' ? 'OBE' : 'CANCELLED';
      http
        .expectOne({ method: 'POST', url: `/api/commitments/1/${action}` })
        .flush(commitment({ status }));
      http.expectOne('/api/scan').flush(result([item(1, { status, classification: status })]));
      fixture.detectChanges();
      expect(dialog.textContent).toContain(
        action === 'obe' ? 'Marked Overcome by Events.' : 'Commitment cancelled.',
      );
      expect(dialog.textContent).toContain('35%');
    });
  }

  it('sends deadline revisions in the preference timezone and retrieves state after a failed mutation', () => {
    load([item(1)]);
    const dialog = openDetail();
    click('Revise deadline', dialog);
    const deadline = dialog.querySelector('input')!;
    expect(deadline.value).toBe('2026-12-07T15:00');
    deadline.value = '2026-12-09T09:30';
    deadline.dispatchEvent(new Event('input'));
    fixture.detectChanges();
    click('Save deadline', dialog);
    const update = http.expectOne({ method: 'PATCH', url: '/api/commitments/1' });
    expect(update.request.body).toEqual({ due_at: '2026-12-09T16:30:00.000Z' });
    update.flush({ detail: 'Unable to update now.' }, { status: 409, statusText: 'Conflict' });
    http.expectOne({ method: 'GET', url: '/api/commitments/1' }).flush(commitment());
    http.expectOne('/api/scan').flush(result([item(1)]));
    fixture.detectChanges();
    expect(dialog.querySelector('[role=alert]')?.textContent).toContain('Unable to update now.');
    expect(dialog.querySelector('input')?.value).toBe('2026-12-09T09:30');
    expect(dialog.open).toBe(true);
  });

  it('refreshes the current Scan when Capture or another workspace action changes it', () => {
    load([]);
    TestBed.inject(ReadyRoomApi).refreshWorkspace();
    http.expectOne('/api/scan').flush(result([item(1)]));
    fixture.detectChanges();
    expect(page.textContent).toContain('Commitment 1');
  });
});
