using IlkTemas.Api.Data;
using Microsoft.EntityFrameworkCore;

namespace IlkTemas.Api.Services;

/// <summary>
/// DSGVO / GDPR retention worker: automatically removes customer photos once their expiration timestamp passes.
/// </summary>
public class PhotoRetentionBackgroundService : BackgroundService
{
    private readonly IServiceScopeFactory _scopeFactory;
    private readonly PhotoStorageService _photoStorage;
    private readonly ILogger<PhotoRetentionBackgroundService> _logger;

    public PhotoRetentionBackgroundService(
        IServiceScopeFactory scopeFactory,
        PhotoStorageService photoStorage,
        ILogger<PhotoRetentionBackgroundService> logger)
    {
        _scopeFactory = scopeFactory;
        _photoStorage = photoStorage;
        _logger = logger;
    }

    protected override async Task ExecuteAsync(CancellationToken stoppingToken)
    {
        while (!stoppingToken.IsCancellationRequested)
        {
            try
            {
                await CleanupExpiredPhotosAsync(stoppingToken);
            }
            catch (Exception ex)
            {
                _logger.LogError(ex, "DSGVO fotoğraf temizleme işlemi sırasında hata oluştu.");
            }

            await Task.Delay(TimeSpan.FromHours(6), stoppingToken);
        }
    }

    private async Task CleanupExpiredPhotosAsync(CancellationToken ct)
    {
        using var scope = _scopeFactory.CreateScope();
        var db = scope.ServiceProvider.GetRequiredService<AppDbContext>();

        var now = DateTime.UtcNow;
        var expired = await db.Contacts
            .Where(c => c.PhotoFileName != null && c.PhotoExpiresAtUtc != null && c.PhotoExpiresAtUtc <= now)
            .ToListAsync(ct);

        if (expired.Count == 0)
            return;

        foreach (var contact in expired)
        {
            _photoStorage.DeletePhoto(contact.PhotoFileName);
            contact.PhotoFileName = null;
            contact.UpdatedAtUtc = now;
        }

        await db.SaveChangesAsync(ct);
        _logger.LogInformation("DSGVO saklama süresi dolan {Count} müşteri fotoğrafı otomatik silindi.", expired.Count);
    }
}
