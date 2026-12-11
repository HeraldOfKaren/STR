export type CommitmentType = 'FIXED' | 'FLEXIBLE';
export type Importance = 'LOW' | 'NORMAL' | 'HIGH';
export type CommitmentStatus = 'OPEN' | 'IN_PROGRESS' | 'COMPLETED' | 'CANCELLED' | 'OBE';
export type Attention =
  | 'OVERDUE'
  | 'AT_RISK'
  | 'NEEDS_ATTENTION'
  | 'MISSED'
  | 'REVIEW'
  | 'SCHEDULED'
  | 'ON_HORIZON'
  | 'UNDATED'
  | 'OUTSIDE_HORIZON'
  | 'COMPLETED'
  | 'CANCELLED'
  | 'OBE';

export interface Assessment {
  commitment_id: number;
  title: string;
  commitment_type: CommitmentType;
  importance: Importance;
  status: CommitmentStatus;
  percent_complete: number;
  classification: Attention;
  explanation: string;
  start_at: string | null;
  end_at: string | null;
  due_at: string | null;
  attention_date: string | null;
  recovery_start_date: string | null;
  remaining_effort_minutes: number | null;
  allocated_minutes: number | null;
  unallocated_minutes: number | null;
  ongoing: boolean;
}

export interface ScanResult {
  as_of: string;
  timezone: string;
  horizon_start: string;
  horizon_end: string;
  capacity_reserve_percent: number;
  daily_capacity: {
    date: string;
    working_minutes: number;
    fixed_occupied_minutes: number;
    reserve_minutes: number;
    available_minutes: number;
    allocated_flexible_minutes: number;
    unallocated_minutes: number;
  }[];
  totals: {
    working_minutes: number;
    fixed_occupied_minutes: number;
    reserve_minutes: number;
    available_capacity_minutes: number;
    allocated_flexible_minutes: number;
    unallocated_capacity_minutes: number;
    overdue_workload_minutes: number;
    overdue_recovery_minutes: number;
    overdue_shortfall_minutes: number;
    undated_workload_minutes: number;
    outside_horizon_workload_minutes: number;
    dated_shortfall_minutes: number;
    estimated_shortfall_minutes: number;
  };
  counts: Record<Attention, number>;
  high_priority_overdue_ids: number[];
  assessments: Assessment[];
}

export interface Commitment {
  id: number;
  title: string;
  description: string | null;
  commitment_type: CommitmentType;
  start_at: string | null;
  end_at: string | null;
  due_at: string | null;
  estimated_effort_minutes: number | null;
  importance: Importance;
  capture_id: number | null;
  status: CommitmentStatus;
  percent_complete: number;
  progress_updated_at: string | null;
  last_user_update_at: string | null;
  recurrence_id: number | null;
  occurrence_date: string | null;
  created_at: string;
  updated_at: string;
  completed_at: string | null;
  remaining_effort_minutes: number | null;
}

export interface Preferences {
  display_name: string;
  timezone: string;
  workday_start: string;
  workday_end: string;
  working_days: number[];
  capacity_reserve_percent: number;
}

export interface Capture {
  id: number;
  source_type: 'MANUAL' | 'NOTE' | 'EMAIL';
  source_text: string;
  created_at: string;
}

export const statusLabel: Record<CommitmentStatus, string> = {
  OPEN: 'Open',
  IN_PROGRESS: 'In progress',
  COMPLETED: 'Completed',
  CANCELLED: 'Cancelled',
  OBE: 'Overcome by Events (OBE)',
};

export function isActive(item: Pick<Commitment, 'status'>): boolean {
  return item.status === 'OPEN' || item.status === 'IN_PROGRESS';
}
