using Docplanner.Listings.Api.Accounts;
using Microsoft.AspNetCore.Diagnostics;
using Microsoft.AspNetCore.Mvc;

namespace Docplanner.Listings.Api.Middleware;

/// <summary>Answers 429 with a Retry-After header when an account is locked after repeated wrong passwords.</summary>
internal sealed class TooManyAttemptsExceptionHandler(IProblemDetailsService problemDetails) : IExceptionHandler
{
    public async ValueTask<bool> TryHandleAsync(HttpContext httpContext, Exception exception, CancellationToken cancellationToken)
    {
        if (exception is not TooManyAttemptsException tooMany)
        {
            return false;
        }

        var seconds = (int)Math.Ceiling(tooMany.RetryAfter.TotalSeconds);
        httpContext.Response.StatusCode = StatusCodes.Status429TooManyRequests;
        httpContext.Response.Headers.RetryAfter = seconds.ToString(System.Globalization.CultureInfo.InvariantCulture);
        return await problemDetails.TryWriteAsync(new ProblemDetailsContext
        {
            HttpContext = httpContext,
            ProblemDetails = new ProblemDetails
            {
                Status = StatusCodes.Status429TooManyRequests,
                Title = "Too many failed log-in attempts",
                Detail = $"Try again in {seconds} seconds.",
            },
        });
    }
}
