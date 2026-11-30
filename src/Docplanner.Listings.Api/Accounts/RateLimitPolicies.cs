namespace Docplanner.Listings.Api.Accounts;

/// <summary>Names of the rate limit policies set up in <c>Program.cs</c>.</summary>
internal static class RateLimitPolicies
{
    /// <summary>Register and log-in: each call runs a deliberately slow password hash.</summary>
    public const string Auth = "auth";

    /// <summary>Starting a session: a call without a valid cookie creates a guest user.</summary>
    public const string Session = "session";
}
