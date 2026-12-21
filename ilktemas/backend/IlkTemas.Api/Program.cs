using IlkTemas.Api.Data;
using IlkTemas.Api.Middleware;
using IlkTemas.Api.Options;
using IlkTemas.Api.Services;
using Microsoft.EntityFrameworkCore;
using Microsoft.OpenApi.Models;

var builder = WebApplication.CreateBuilder(args);

// Support running as a Windows Service on the office server
builder.Host.UseWindowsService();

// Bind options
builder.Services.Configure<IlkTemasOptions>(builder.Configuration.GetSection(IlkTemasOptions.SectionName));
builder.Services.Configure<JtlWawiOptions>(builder.Configuration.GetSection(JtlWawiOptions.SectionName));
builder.Services.Configure<JtlAmeiseOptions>(builder.Configuration.GetSection(JtlAmeiseOptions.SectionName));
builder.Services.Configure<JtlCsvExportOptions>(builder.Configuration.GetSection(JtlCsvExportOptions.SectionName));
builder.Services.Configure<JtlSqlDirectOptions>(builder.Configuration.GetSection(JtlSqlDirectOptions.SectionName));

var ilkTemasOpts = builder.Configuration.GetSection(IlkTemasOptions.SectionName).Get<IlkTemasOptions>() ?? new IlkTemasOptions();
var dbPath = Path.IsPathRooted(ilkTemasOpts.DatabasePath)
    ? ilkTemasOpts.DatabasePath
    : Path.Combine(builder.Environment.ContentRootPath, ilkTemasOpts.DatabasePath);
var dbDir = Path.GetDirectoryName(dbPath);
if (!string.IsNullOrWhiteSpace(dbDir))
    Directory.CreateDirectory(dbDir);

builder.Services.AddDbContext<AppDbContext>(options =>
    options.UseSqlite($"Data Source={dbPath}"));

builder.Services.AddSingleton<PhotoStorageService>();
builder.Services.AddSingleton<JtlAmeiseService>();
builder.Services.AddSingleton<JtlCsvExportService>();
builder.Services.AddSingleton<JtlSqlDirectService>();
builder.Services.AddHostedService<PhotoRetentionBackgroundService>();

builder.Services.AddHttpClient<JtlWawiApiClient>((sp, client) =>
{
    var jtlOpts = builder.Configuration.GetSection(JtlWawiOptions.SectionName).Get<JtlWawiOptions>() ?? new JtlWawiOptions();
    client.Timeout = TimeSpan.FromSeconds(Math.Clamp(jtlOpts.TimeoutSeconds, 5, 60));
});

builder.Services.AddControllers();
builder.Services.AddCors(options =>
{
    options.AddDefaultPolicy(policy =>
        policy.AllowAnyOrigin().AllowAnyHeader().AllowAnyMethod());
});

builder.Services.AddEndpointsApiExplorer();
builder.Services.AddSwaggerGen(c =>
{
    c.SwaggerDoc("v1", new OpenApiInfo
    {
        Title = "İlkTemas Ofis API",
        Version = "v1",
        Description = "Yazarkasa ilk temas, QR kod, müşteri fotoğrafı ve JTL-Wawi 1.9/1.10+ REST API entegrasyon servisi."
    });
    c.AddSecurityDefinition("ApiKey", new OpenApiSecurityScheme
    {
        Description = "Ofis cihazı veya Kiosk API anahtarı (Header: X-Api-Key)",
        Name = "X-Api-Key",
        In = ParameterLocation.Header,
        Type = SecuritySchemeType.ApiKey
    });
    c.AddSecurityRequirement(new OpenApiSecurityRequirement
    {
        {
            new OpenApiSecurityScheme
            {
                Reference = new OpenApiReference { Type = ReferenceType.SecurityScheme, Id = "ApiKey" }
            },
            Array.Empty<string>()
        }
    });
});

var app = builder.Build();

// Ensure SQLite database and schema exist automatically on first launch
using (var scope = app.Services.CreateScope())
{
    var db = scope.ServiceProvider.GetRequiredService<AppDbContext>();
    db.Database.EnsureCreated();

    // Idempotent SQLite column upgrade for newly added Firma/Inhaber fields
    var conn = db.Database.GetDbConnection();
    conn.Open();
    var existingCols = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
    using (var cmd = conn.CreateCommand())
    {
        cmd.CommandText = "PRAGMA table_info(Contacts);";
        using var reader = cmd.ExecuteReader();
        while (reader.Read())
        {
            existingCols.Add(reader.GetString(1));
        }
    }

    var newCols = new[]
    {
        ("CompanyZipCity", "TEXT NULL"),
        ("OwnerTaxId", "TEXT NULL"),
        ("OwnerFullName", "TEXT NULL"),
        ("OwnerBirthDate", "TEXT NULL"),
        ("OwnerStreet", "TEXT NULL"),
        ("OwnerZipCity", "TEXT NULL"),
        ("OwnerZipCode", "TEXT NULL"),
        ("OwnerCity", "TEXT NULL"),
        ("Salutation", "TEXT NULL")
    };

    foreach (var (colName, colType) in newCols)
    {
        if (!existingCols.Contains(colName))
        {
            using var alterCmd = conn.CreateCommand();
            alterCmd.CommandText = $"ALTER TABLE Contacts ADD COLUMN \"{colName}\" {colType};";
            alterCmd.ExecuteNonQuery();
        }
    }
}

app.UseSwagger();
app.UseSwaggerUI();

app.UseCors();
app.UseMiddleware<ApiKeyAuthMiddleware>();
app.MapControllers();

app.Run();
