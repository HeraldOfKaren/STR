import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { apiErrorInterceptor } from '../../core/interceptors/error.interceptor';
import { Proposal } from '../../core/ready-room.models';
import { CapturePanel } from './capture';

const proposal: Proposal = {
  title: 'Review supply list',
  description: 'Check the fictional records',
  commitment_type: 'FLEXIBLE',
  importance: 'HIGH',
  start_at: null,
  end_at: null,
  due_at: '2026-12-07T22:00:00Z',
  estimated_effort_minutes: 60,
  source_excerpt: 'Review supply list',
  effort_is_estimated: true,
  uncertainties: ['Confirm the deadline.'],
};

describe('Unified Capture', () => {
  let fixture: ComponentFixture<CapturePanel>;
  let http: HttpTestingController;
  let page: HTMLElement;

  beforeEach(() => {
    TestBed.configureTestingModule({
      imports: [CapturePanel],
      providers: [
        provideHttpClient(withInterceptors([apiErrorInterceptor])),
        provideHttpClientTesting(),
      ],
    });
    fixture = TestBed.createComponent(CapturePanel);
    page = fixture.nativeElement;
    http = TestBed.inject(HttpTestingController);
    fixture.detectChanges();
  });

  afterEach(() => http.verify());

  async function render(): Promise<void> {
    await Promise.resolve();
    fixture.detectChanges();
  }

  async function load(available: boolean): Promise<void> {
    http.expectOne('/api/preferences').flush({ timezone: 'America/Denver' });
    http.expectOne('/api/capture/capabilities').flush({ available });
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

  async function fill(selector: string, value: string, scope: ParentNode = page): Promise<void> {
    const input = scope.querySelector<HTMLInputElement>(selector)!;
    expect(input, selector).toBeTruthy();
    input.value = value;
    input.dispatchEvent(
      new Event(input.tagName === 'SELECT' ? 'change' : 'input', { bubbles: true }),
    );
    await render();
  }

  it('can switch to manual entry without AI and atomically retain the original note', async () => {
    await load(false);
    expect(page.textContent).toContain('AI-assisted extraction is not configured');
    expect(page.textContent).not.toContain('Identify commitments');
    await fill('textarea', 'Fictional note: check the supply list.');
    await click('Enter manually');
    await fill('input[required]', 'Check the supply list');
    await click('Add commitment');
    const request = http.expectOne({ method: 'POST', url: '/api/capture/confirm' });
    expect(request.request.body).toMatchObject({
      source_type: 'NOTE',
      source_text: 'Fictional note: check the supply list.',
      proposals: [
        {
          title: 'Check the supply list',
          commitment_type: 'FLEXIBLE',
          due_at: null,
          estimated_effort_minutes: 30,
          importance: 'NORMAL',
        },
      ],
    });
    request.flush([{ id: 1 }]);
  });

  it('creates a fixed appointment using the user timezone and rejects a reversed interval', async () => {
    await load(false);
    await click('Manual entry');
    await fill('input[required]', 'Records appointment');
    await fill('select', 'FIXED');
    await fill('input[type=datetime-local]:first-of-type', '2026-12-07T10:00');
    const times = page.querySelectorAll<HTMLInputElement>('input[type=datetime-local]');
    times[1].value = '2026-12-07T09:00';
    times[1].dispatchEvent(new Event('input', { bubbles: true }));
    await click('Add commitment');
    expect(page.textContent).toContain('End time must be later');
    http.expectNone('/api/commitments');
    times[1].value = '2026-12-07T11:00';
    times[1].dispatchEvent(new Event('input', { bubbles: true }));
    await click('Add commitment');
    const request = http.expectOne({ method: 'POST', url: '/api/commitments' });
    expect(request.request.body).toMatchObject({
      commitment_type: 'FIXED',
      start_at: '2026-12-07T17:00:00.000Z',
      end_at: '2026-12-07T18:00:00.000Z',
      due_at: null,
      estimated_effort_minutes: null,
    });
    request.flush({ id: 2 });
  });

  it('keeps text through extraction errors, edits a suggestion, removes one, and explicitly confirms', async () => {
    await load(true);
    await click('Paste email');
    const source = 'Fictional email: Review supply list and archive the old checklist.';
    await fill('textarea', source);
    await click('Identify commitments');
    const first = http.expectOne({ method: 'POST', url: '/api/capture/extract' });
    expect(first.request.body).toEqual({ source_type: 'EMAIL', source_text: source });
    expect(page.textContent).toContain('Reading your text');
    first.flush({ detail: 'Provider timed out.' }, { status: 504, statusText: 'Timeout' });
    await render();
    expect(page.querySelector('textarea')?.value).toBe(source);
    expect(page.querySelector('[role=alert]')?.textContent).toContain('Provider timed out.');
    await click('Identify commitments');
    http.expectOne('/api/capture/extract').flush({
      outcome: 'PROPOSALS_FOUND',
      proposals: [proposal, { ...proposal, title: 'Archive checklist' }],
      uncertainties: ['Verify the email context.'],
    });
    await render();
    http.expectNone('/api/capture/confirm');
    expect(page.textContent).toContain('Confirm the deadline.');
    expect(page.textContent).toContain('Verify the email context.');
    await fill('input[required]', 'Review revised supply list', page.querySelector('.proposal')!);
    await click('Remove suggestion 2');
    await click('Confirm 1 commitment');
    const request = http.expectOne('/api/capture/confirm');
    expect(request.request.body).toMatchObject({
      source_type: 'EMAIL',
      source_text: source,
      proposals: [{ title: 'Review revised supply list', importance: 'HIGH' }],
    });
    expect(request.request.body.proposals).toHaveLength(1);
    request.flush({ detail: 'Database unavailable.' }, { status: 503, statusText: 'Unavailable' });
    await render();
    expect(page.querySelector<HTMLInputElement>('.proposal input')?.value).toBe(
      'Review revised supply list',
    );
    expect(page.querySelector('[role=alert]')?.textContent).toContain('Database unavailable.');
    http.expectNone('/api/capture/confirm');
  });

  it('offers manual entry when extraction finds no commitments', async () => {
    await load(true);
    await fill('textarea', 'Fictional update for awareness only.');
    await click('Identify commitments');
    http.expectOne('/api/capture/extract').flush({
      outcome: 'NO_ACTIONABLE_COMMITMENTS',
      proposals: [],
      uncertainties: [],
    });
    await render();
    expect(page.textContent).toContain('No commitments to confirm.');
    expect(page.textContent).toContain('Enter manually');
  });
});
