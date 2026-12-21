using IlkTemas.Api.Services;
using Microsoft.AspNetCore.Mvc;

namespace IlkTemas.Api.Controllers;

[ApiController]
[Route("api/[controller]")]
public class HealthController : ControllerBase
{
    private readonly JtlWawiApiClient _jtlClient;
    private readonly JtlAmeiseService _ameiseService;
    private readonly JtlCsvExportService _csvExportService;
    private readonly JtlSqlDirectService _sqlDirectService;

    public HealthController(
        JtlWawiApiClient jtlClient,
        JtlAmeiseService ameiseService,
        JtlCsvExportService csvExportService,
        JtlSqlDirectService sqlDirectService)
    {
        _jtlClient = jtlClient;
        _ameiseService = ameiseService;
        _csvExportService = csvExportService;
        _sqlDirectService = sqlDirectService;
    }

    [HttpGet]
    public IActionResult Get()
    {
        var mode = _sqlDirectService.IsConfigured
            ? "SqlDirect"
            : (_csvExportService.IsConfigured
                ? "CsvExport"
                : (_ameiseService.IsConfigured ? "AmeiseCli" : (_jtlClient.IsConfigured ? "RestApi" : "None")));

        return Ok(new
        {
            status = "ok",
            service = "IlkTemas.Api",
            jtlConfigured = mode != "None",
            jtlMode = mode,
            serverTimeUtc = DateTime.UtcNow
        });
    }
}
