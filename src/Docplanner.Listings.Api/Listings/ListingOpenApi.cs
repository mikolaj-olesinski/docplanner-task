using System.Text.Json.Nodes;
using Microsoft.AspNetCore.OpenApi;
using Microsoft.OpenApi;

namespace Docplanner.Listings.Api.Listings;

/// <summary>
/// Adds to the OpenAPI document what ASP.NET Core does not read from <see cref="ListingQuery"/>:
/// the description of each query parameter and the accepted values of <c>market</c> and <c>sort</c>.
/// </summary>
internal static class ListingOpenApi
{
    private static readonly Dictionary<string, string[]> AllowedValues = new()
    {
        ["market"] = ["primary", "secondary"],
        ["sort"] = ["relevance", "newest", "priceAsc", "priceDesc", "pricePerM2Asc", "areaDesc"],
    };

    private static readonly Dictionary<string, string> Descriptions = new()
    {
        ["q"] = "Words to find in the title or description. Every word must appear; accents and case are ignored.",
        ["city"] = "Only offers in this city. Accents and case are ignored.",
        ["district"] = "Only offers in this district. Accents and case are ignored.",
        ["minPrice"] = "Lowest price in PLN.",
        ["maxPrice"] = "Highest price in PLN.",
        ["minArea"] = "Smallest area in square metres.",
        ["maxArea"] = "Largest area in square metres.",
        ["minRooms"] = "Fewest rooms.",
        ["maxRooms"] = "Most rooms.",
        ["market"] = "Only `primary` or only `secondary` market offers.",
        ["balcony"] = "`true` keeps only offers whose description says there is a balcony, loggia or terrace. Unprocessed offers are excluded.",
        ["parking"] = "`true` keeps only offers with a garage or parking space.",
        ["elevator"] = "`true` keeps only offers in a building with an elevator.",
        ["maxFee"] = "Highest monthly building fee in PLN. Offers without a stated fee are excluded.",
        ["sort"] = "Sort order: `relevance`, `newest`, `priceAsc`, `priceDesc`, `pricePerM2Asc` or `areaDesc`. Defaults to `relevance` when `q` is given, otherwise `newest`.",
        ["page"] = "Page number, starting at 1.",
        ["pageSize"] = "Offers per page, 1 to 100.",
    };

    public static Task DescribeQuery(OpenApiOperation operation, OpenApiOperationTransformerContext context, CancellationToken cancellationToken)
    {
        foreach (var parameter in operation.Parameters ?? [])
        {
            if (parameter is not OpenApiParameter { Name: { } name } openApiParameter)
            {
                continue;
            }

            if (Descriptions.TryGetValue(name, out var description))
            {
                openApiParameter.Description = description;
            }

            if (AllowedValues.TryGetValue(name, out var values) && openApiParameter.Schema is OpenApiSchema schema)
            {
                schema.Enum = values.Select(value => (JsonNode)JsonValue.Create(value)!).ToList();
            }
        }

        return Task.CompletedTask;
    }
}
