import { HttpErrorResponse, HttpInterceptorFn } from '@angular/common/http';
import { catchError, throwError } from 'rxjs';

export class ApiRequestError extends Error {
  constructor(readonly response: HttpErrorResponse) {
    super(
      response.status === 0
        ? 'The backend could not be reached.'
        : `The request failed (HTTP ${response.status}).`,
      { cause: response },
    );
  }
}

export const apiErrorInterceptor: HttpInterceptorFn = (request, next) =>
  next(request).pipe(
    catchError((error: unknown) =>
      throwError(() => (error instanceof HttpErrorResponse ? new ApiRequestError(error) : error)),
    ),
  );
