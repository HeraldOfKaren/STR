import { Assessment, ScanResult, isActive } from '../../core/ready-room.models';
import { localDay } from '../../shared/format';

export const PREVIEW_LIMIT = 3;

export function scanView(scan: ScanResult) {
  const active = scan.assessments.filter(isActive);
  const missedOrOverdue = active.filter(
    ({ classification }) => classification === 'OVERDUE' || classification === 'MISSED',
  );
  const escalated = missedOrOverdue.filter((item) =>
    scan.high_priority_overdue_ids.includes(item.commitment_id),
  );
  const needs = active.filter(({ classification }) => classification === 'NEEDS_ATTENTION');
  const scheduled = active.filter(
    (item): item is Assessment & { start_at: string } =>
      item.classification === 'SCHEDULED' && item.start_at !== null,
  );
  const today = scheduled
    .filter((item) => item.ongoing || localDay(item.start_at, scan.timezone) === scan.horizon_start)
    .sort((a, b) => Date.parse(a.start_at) - Date.parse(b.start_at));
  const horizon = [
    ...active.filter(({ classification }) => classification === 'ON_HORIZON'),
    ...scheduled.filter((item) => !today.includes(item)),
  ];
  const horizonDate = (item: Assessment) =>
    item.attention_date ??
    (item.start_at ? localDay(item.start_at, scan.timezone) : scan.horizon_end);
  horizon.sort(
    (a, b) =>
      horizonDate(a).localeCompare(horizonDate(b)) ||
      (a.start_at && b.start_at ? Date.parse(a.start_at) - Date.parse(b.start_at) : 0),
  );

  return {
    activeCount: active.length,
    conflicts: active.filter(
      (item) =>
        item.classification === 'AT_RISK' ||
        (item.classification === 'OVERDUE' && (item.unallocated_minutes ?? 0) > 0),
    ),
    attention: [...escalated, ...needs],
    today,
    flexibleToday: needs,
    horizon,
    reconciliation: missedOrOverdue,
    worthChecking: active.filter(({ classification }) => classification === 'REVIEW'),
    outsideCount: scan.counts.OUTSIDE_HORIZON,
    undatedCount: scan.counts.UNDATED,
  };
}

export function workloadSummary(view: ReturnType<typeof scanView>): string {
  const { conflicts, attention, reconciliation, worthChecking, undatedCount, outsideCount } = view;
  if (conflicts.length === 1) {
    const item = conflicts[0];
    return item.classification === 'OVERDUE'
      ? `You need more time to catch up on “${item.title}”.`
      : `“${item.title}” is at risk.`;
  }
  if (conflicts.length > 1)
    return `${conflicts.length} commitments need more time than the Scan can find.`;
  if (attention.length === 1) return 'One commitment needs your attention today.';
  if (attention.length > 1) return `${attention.length} commitments need your attention today.`;
  if (reconciliation.length) return 'Some outstanding commitments need reconciliation.';
  if (worthChecking.length === 1) return 'One undated commitment is worth checking.';
  if (worthChecking.length > 1)
    return `${worthChecking.length} undated commitments are worth checking.`;
  if (!view.activeCount) return 'You have no outstanding commitments.';
  if (outsideCount) return 'Some commitments are outside the 30-day capacity assessment.';
  if (undatedCount) return 'No urgent work is flagged. Undated work is tracked separately.';
  return 'Your commitments within the Scan horizon are currently manageable.';
}
