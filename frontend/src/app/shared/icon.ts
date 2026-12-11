import { Component, input } from '@angular/core';

export type IconName =
  | 'compass'
  | 'plus'
  | 'scan'
  | 'list'
  | 'repeat'
  | 'settings'
  | 'print'
  | 'user'
  | 'refresh'
  | 'calendar'
  | 'arrow'
  | 'alert'
  | 'warning'
  | 'clock'
  | 'review'
  | 'check'
  | 'close'
  | 'chevron'
  | 'back'
  | 'file'
  | 'activity';

@Component({
  selector: 'app-icon',
  host: { 'aria-hidden': 'true' },
  styles: ':host{display:inline-flex;flex:none;vertical-align:middle} svg{width:1em;height:1em}',
  template: `
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      stroke-width="1.7"
      stroke-linecap="round"
      stroke-linejoin="round"
      focusable="false"
    >
      @switch (name()) {
        @case ('compass') {
          <circle cx="12" cy="12" r="9.5" />
          <path d="m15.8 8.2-2.1 5.5-5.5 2.1 2.1-5.5Z" />
        }
        @case ('plus') {
          <path d="M12 5v14M5 12h14" />
        }
        @case ('scan') {
          <rect x="3" y="4" width="18" height="16" rx="2" />
          <path d="M7 9h10M7 13h6" />
        }
        @case ('list') {
          <path d="M9 6h11M9 12h11M9 18h11M4 6h.01M4 12h.01M4 18h.01" stroke-width="2" />
        }
        @case ('repeat') {
          <path d="m17 2 4 4-4 4M3 11V9a3 3 0 0 1 3-3h15M7 22l-4-4 4-4m14-1v2a3 3 0 0 1-3 3H3" />
        }
        @case ('settings') {
          <path d="M4 6h16M4 12h16M4 18h16" />
          <circle cx="9" cy="6" r="2" fill="var(--navigation)" />
          <circle cx="15" cy="12" r="2" fill="var(--navigation)" />
          <circle cx="8" cy="18" r="2" fill="var(--navigation)" />
        }
        @case ('print') {
          <path d="M6 8V3h12v5M6 17H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2M6 14h12v7H6zM6 11h.01" />
        }
        @case ('user') {
          <circle cx="12" cy="8" r="3" />
          <path d="M5 20v-1a7 7 0 0 1 14 0v1" />
        }
        @case ('refresh') {
          <path d="M20 10a8 8 0 1 0-1.4 7.2M20 4v6h-6" />
        }
        @case ('calendar') {
          <rect x="3" y="5" width="18" height="16" rx="2" />
          <path d="M16 3v4M8 3v4M3 10h18" />
        }
        @case ('arrow') {
          <path d="M5 12h14m-5-5 5 5-5 5" />
        }
        @case ('back') {
          <path d="M19 12H5m5-5-5 5 5 5" />
        }
        @case ('alert') {
          <circle cx="12" cy="12" r="9" />
          <path d="M12 8v4m0 4h.01" stroke-width="2" />
        }
        @case ('warning') {
          <path d="M10.3 4.8a2 2 0 0 1 3.4 0l7 12.2a2 2 0 0 1-1.7 3H5a2 2 0 0 1-1.7-3Z" />
          <path d="M12 9v4m0 3h.01" stroke-width="2" />
        }
        @case ('clock') {
          <circle cx="12" cy="12" r="9" />
          <path d="M12 7v5l3 2" />
        }
        @case ('review') {
          <circle cx="10.5" cy="10.5" r="6.5" />
          <path d="m16 16 4 4M8 10.5h5" />
        }
        @case ('check') {
          <path d="m5 12 4 4L19 6" />
        }
        @case ('close') {
          <path d="m6 6 12 12M18 6 6 18" />
        }
        @case ('chevron') {
          <path d="m9 6 6 6-6 6" />
        }
        @case ('file') {
          <path
            d="M13 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-9zm0 0v7h7M8 14h8m-8 3h6"
          />
        }
        @case ('activity') {
          <path d="M3 12h4l3-7 4 14 3-7h4" />
        }
      }
    </svg>
  `,
})
export class Icon {
  readonly name = input.required<IconName>();
}
