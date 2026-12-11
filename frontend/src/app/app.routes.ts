import { Routes } from '@angular/router';

import { CounterComponent } from './features/counter/counter.component';
import { ScanComponent } from './features/scan/scan';

export const routes: Routes = [
  { path: '', component: ScanComponent, title: 'My Scan | Ready Room' },
  {
    path: 'commitments',
    loadComponent: () => import('./features/inventory/inventory').then((m) => m.Inventory),
    title: 'All Commitments | Ready Room',
  },
  {
    path: 'rhythms',
    loadComponent: () => import('./features/rhythms/rhythms').then((m) => m.Rhythms),
    title: 'Rhythms | Ready Room',
  },
  {
    path: 'preferences',
    loadComponent: () => import('./features/preferences/preferences').then((m) => m.Preferences),
    title: 'Preferences | Ready Room',
  },
  {
    path: 'daily-brief',
    loadComponent: () => import('./features/daily-brief/daily-brief').then((m) => m.DailyBrief),
    title: 'Daily brief | Ready Room',
  },
  { path: 'diagnostics', component: CounterComponent, title: 'Diagnostics | Ready Room' },
  { path: '**', redirectTo: '' },
];
