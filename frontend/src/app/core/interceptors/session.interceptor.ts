import { HttpErrorResponse, HttpInterceptorFn } from '@angular/common/http';
import { inject, Injector } from '@angular/core';
import { catchError, throwError } from 'rxjs';
import { AuthSession } from '../auth-session';

const publicPaths = new Set([
  '/api/health',
  '/api/version',
  '/api/auth/status',
  '/api/auth/login',
  '/api/auth/logout',
]);

export const sessionInterceptor: HttpInterceptorFn = (request, next) => {
  const injector = inject(Injector);
  const path = request.url.split('?')[0];
  return next(request).pipe(
    catchError((error: unknown) => {
      if (
        error instanceof HttpErrorResponse &&
        error.status === 401 &&
        path.startsWith('/api/') &&
        !publicPaths.has(path)
      ) {
        injector.get(AuthSession).expire();
      }
      return throwError(() => error);
    }),
  );
};
