import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter, Router } from '@angular/router';
import { App } from './app';
import { routes } from './app.routes';
import { Commitment, Preferences, Recurrence } from './core/ready-room.models';

const preferences: Preferences = {
  display_name: 'Maverick',
  timezone: 'America/Denver',
  working_days: [0, 1, 2, 3, 4],
  workday_start: '08:00:00',
  workday_end: '17:00:00',
  capacity_reserve_percent: 20,
};
const work: Commitment = {
  id: 42,
  title: 'File inventory',
  description: 'Records from the fictional office',
  commitment_type: 'FLEXIBLE',
  importance: 'NORMAL',
  estimated_effort_minutes: 60,
  start_at: null,
  end_at: null,
  due_at: '2026-12-09T22:00:00Z',
  capture_id: null,
  status: 'OPEN',
  percent_complete: 0,
  progress_updated_at: null,
  last_user_update_at: null,
  recurrence_id: null,
  occurrence_date: null,
  created_at: '2026-12-07T15:00:00Z',
  updated_at: '2026-12-07T15:00:00Z',
  completed_at: null,
  remaining_effort_minutes: 60,
};
const recurrence: Recurrence = {
  id: 5,
  title: 'Review supplies',
  description: null,
  commitment_type: 'FLEXIBLE',
  importance: 'NORMAL',
  estimated_effort_minutes: 30,
  duration_minutes: null,
  frequency: 'WEEKLY',
  anchor_date: '2026-12-08',
  local_time: '09:00:00',
  active: true,
  created_at: work.created_at,
  updated_at: work.updated_at,
};
const scan = {
  as_of: '2026-12-07T15:00:00Z',
  timezone: preferences.timezone,
  horizon_start: '2026-12-07',
  horizon_end: '2027-01-05',
  high_priority_overdue_ids: [],
  counts: { UNDATED: 0, OUTSIDE_HORIZON: 0 },
  assessments: [
    {
      commitment_id: 42,
      classification: 'ON_HORIZON',
      title: work.title,
      status: work.status,
      attention_date: '2026-12-08',
      due_at: work.due_at,
      remaining_effort_minutes: 60,
    },
  ],
};

describe('Ready Room product routes', () => {
  let fixture: ComponentFixture<App>;
  let http: HttpTestingController;
  let page: HTMLElement;
  let router: Router;

  beforeEach(() => {
    TestBed.configureTestingModule({
      imports: [App],
      providers: [provideRouter(routes), provideHttpClient(), provideHttpClientTesting()],
    });
    fixture = TestBed.createComponent(App);
    http = TestBed.inject(HttpTestingController);
    router = TestBed.inject(Router);
    page = fixture.nativeElement;
    fixture.detectChanges();
    http.expectOne('/api/auth/status').flush({ enabled: false, authenticated: false });
    fixture.detectChanges();
    http.expectOne('/api/preferences').flush(preferences);
    http.expectOne('/api/version').flush({ version: 'local' });
    // jsdom does not implement the native dialog methods used by Chrome.
    const prototype = HTMLDialogElement.prototype;
    prototype.showModal = function () {
      this.open = true;
    };
    prototype.close = function () {
      this.open = false;
      this.dispatchEvent(new Event('close'));
    };
  });

  afterEach(() => http.verify());

  async function render(): Promise<void> {
    await Promise.resolve();
    fixture.detectChanges();
  }

  async function go(path: string): Promise<void> {
    await router.navigateByUrl(path);
    await render();
  }

  async function fill(selector: string, value: string): Promise<void> {
    const control = page.querySelector<HTMLInputElement>(selector)!;
    expect(control, selector).toBeTruthy();
    control.value = value;
    control.dispatchEvent(
      new Event(control.tagName === 'SELECT' ? 'change' : 'input', { bubbles: true }),
    );
    await render();
  }

  async function click(label: string): Promise<void> {
    const button = [...page.querySelectorAll('button')].find(
      (el) => (el.getAttribute('aria-label') ?? el.textContent?.trim()) === label,
    );
    expect(button, label).toBeDefined();
    button!.click();
    await render();
  }

  it('filters inventory through the backend and edits a commitment in the reusable panel', async () => {
    await go('/commitments?search=inventory&type=FLEXIBLE&status=COMPLETED');
    const historical = { ...work, status: 'COMPLETED', percent_complete: 100 };
    const list = http.expectOne((request) => request.url === '/api/commitments');
    expect(list.request.params.get('search')).toBe('inventory');
    expect(list.request.params.get('status')).toBe('COMPLETED');
    expect(list.request.params.get('commitment_type')).toBe('FLEXIBLE');
    list.flush([historical]);
    await render();
    expect(page.querySelector('.feature-list')?.textContent).toContain('Completed');
    await go('/commitments');
    http
      .expectOne('/api/commitments')
      .flush([work, { ...historical, title: 'Historical only', id: 12 }]);
    await render();
    expect(page.querySelector('.feature-list')?.textContent).not.toContain('Historical only');
    await click('Review File inventory');
    http.expectOne('/api/commitments/42').flush(work);
    http.expectOne('/api/scan').flush(scan);
    await render();
    await click('Edit details');
    await fill('#details-editor input[required]', 'File updated inventory');
    await click('Save details');
    const edit = http.expectOne({ method: 'PATCH', url: '/api/commitments/42' });
    expect(edit.request.body).toMatchObject({
      title: 'File updated inventory',
      due_at: work.due_at,
    });
    expect(edit.request.body.status).toBeUndefined();
    const edited = { ...work, title: 'File updated inventory' };
    edit.flush(edited);
    http.expectOne('/api/commitments').flush([edited]);
    http.expectOne('/api/scan').flush(scan);
    await render();
    expect(page.querySelector('#inventory-detail-title')?.textContent).toBe(
      'File updated inventory',
    );
  });

  it('creates, edits and pauses a recurring responsibility using the recurrence contract', async () => {
    const load = (items: Recurrence[]) => {
      http.expectOne({ url: '/api/recurrences', method: 'GET' }).flush(items);
      http
        .expectOne((request) => request.url === '/api/commitments' && request.params.has('from_at'))
        .flush([]);
    };
    await go('/rhythms');
    load([]);
    await render();
    await click('Add rhythm');
    await fill('input[name=title]', recurrence.title);
    await fill('input[name=anchor]', recurrence.anchor_date);
    await click('Save rhythm');
    const create = http.expectOne({ url: '/api/recurrences', method: 'POST' });
    expect(create.request.body).toMatchObject({
      title: recurrence.title,
      frequency: 'WEEKLY',
      duration_minutes: null,
      active: true,
    });
    create.flush(recurrence);
    load([recurrence]);
    await render();
    await click('Edit Review supplies');
    await fill('select[name=frequency]', 'QUARTERLY');
    await click('Save rhythm');
    const update = http.expectOne({ url: '/api/recurrences/5', method: 'PATCH' });
    expect(update.request.body.frequency).toBe('QUARTERLY');
    expect(update.request.body.id).toBeUndefined();
    const updated = { ...recurrence, frequency: 'QUARTERLY' } as const;
    update.flush(updated);
    load([updated]);
    await render();
    await click('Pause Review supplies');
    const pause = http.expectOne({ url: '/api/recurrences/5', method: 'PATCH' });
    expect(pause.request.body).toEqual({ active: false });
    const paused = { ...updated, active: false };
    pause.flush(paused);
    load([paused]);
    await render();
    expect(page.querySelector('.feature-list')?.textContent).toContain('Inactive');
  });

  it('updates preferences and renders a new Scan with the saved display name', async () => {
    await go('/preferences');
    await fill('[name=display_name]', 'Alex');
    await fill('[name=capacity_reserve_percent]', '35');
    await click('Save preferences');
    const request = http.expectOne({ method: 'PATCH', url: '/api/preferences' });
    expect(request.request.body).toMatchObject({
      display_name: 'Alex',
      capacity_reserve_percent: 35,
    });
    request.flush({ ...preferences, display_name: 'Alex', capacity_reserve_percent: 35 });
    await render();
    expect(page.querySelector('.identity')?.textContent).toContain('Alex');
    await go('/');
    http.expectOne('/api/scan').flush(scan);
    await render();
    expect(page.querySelector('h1')?.textContent).toContain('Good morning, Alex.');
  });

  it('prints the current daily brief with distinct attention dates and deadlines', async () => {
    await go('/daily-brief');
    http.expectOne('/api/scan').flush(scan);
    await render();
    const brief = page.querySelector('article')!;
    expect(brief.textContent).toContain('Ready Room');
    expect(brief.textContent).toContain('Maverick');
    expect(brief.textContent).toContain('Start by tomorrow');
    expect(brief.textContent).toContain('Due Wednesday at 3:00 PM');
    const print = vi.spyOn(window, 'print').mockImplementation(() => undefined);
    await click('Print brief');
    expect(print).toHaveBeenCalledOnce();
    print.mockRestore();
  });
});
