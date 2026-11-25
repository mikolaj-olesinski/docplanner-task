FROM mcr.microsoft.com/dotnet/aspnet:10.0.15@sha256:aac50ceef10391e78a899e3d2ccd00bbafa2dcb56ccf4586cbccf00edb84fc21

WORKDIR /app
COPY . .
USER $APP_UID
EXPOSE 8080

ENTRYPOINT ["dotnet", "Docplanner.Listings.Api.dll"]
