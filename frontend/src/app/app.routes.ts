import { Routes } from '@angular/router';

import { CounterComponent } from './features/counter/counter.component';
import { ScanComponent } from './features/scan/scan';

export const routes: Routes = [
  { path: '', component: ScanComponent, title: 'My Scan | Ready Room' },
  { path: 'diagnostics', component: CounterComponent, title: 'Diagnostics | Ready Room' },
  { path: '**', redirectTo: '' },
];
