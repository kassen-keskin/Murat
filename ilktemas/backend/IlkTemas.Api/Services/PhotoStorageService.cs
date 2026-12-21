using IlkTemas.Api.Options;
using Microsoft.Extensions.Options;

namespace IlkTemas.Api.Services;

public class PhotoStorageService
{
    private static readonly HashSet<string> AllowedExtensions = new(StringComparer.OrdinalIgnoreCase)
    {
        ".jpg", ".jpeg", ".png", ".webp"
    };

    private readonly string _storageDir;
    private readonly long _maxBytes;

    public PhotoStorageService(IOptions<IlkTemasOptions> options, IWebHostEnvironment env)
    {
        var opts = options.Value;
        _storageDir = Path.IsPathRooted(opts.PhotoStoragePath)
            ? opts.PhotoStoragePath
            : Path.Combine(env.ContentRootPath, opts.PhotoStoragePath);
        _maxBytes = Math.Max(1, opts.MaxPhotoSizeMb) * 1024L * 1024L;
        Directory.CreateDirectory(_storageDir);
    }

    public async Task<string> SavePhotoAsync(string publicCode, IFormFile file, CancellationToken ct = default)
    {
        if (file == null || file.Length == 0)
            throw new ArgumentException("Fotoğraf dosyası boş.");

        if (file.Length > _maxBytes)
            throw new ArgumentException($"Fotoğraf boyutu en fazla {_maxBytes / (1024 * 1024)} MB olabilir.");

        var ext = Path.GetExtension(file.FileName);
        if (string.IsNullOrWhiteSpace(ext) || !AllowedExtensions.Contains(ext))
            ext = ".jpg";

        var safeCode = SanitizeFilePart(publicCode);
        var fileName = $"{safeCode}_{DateTime.UtcNow:yyyyMMddHHmmss}{ext.ToLowerInvariant()}";
        var fullPath = Path.Combine(_storageDir, fileName);

        await using var stream = new FileStream(fullPath, FileMode.Create, FileAccess.Write, FileShare.None);
        await file.CopyToAsync(stream, ct);

        return fileName;
    }

    public string? GetFullPath(string? fileName)
    {
        if (string.IsNullOrWhiteSpace(fileName))
            return null;

        var safeName = Path.GetFileName(fileName);
        var fullPath = Path.Combine(_storageDir, safeName);
        return File.Exists(fullPath) ? fullPath : null;
    }

    public string GetContentType(string fileName)
    {
        var ext = Path.GetExtension(fileName).ToLowerInvariant();
        return ext switch
        {
            ".png" => "image/png",
            ".webp" => "image/webp",
            _ => "image/jpeg"
        };
    }

    public void DeletePhoto(string? fileName)
    {
        var path = GetFullPath(fileName);
        if (path != null)
        {
            try
            {
                File.Delete(path);
            }
            catch
            {
                // Best-effort cleanup
            }
        }
    }

    private static string SanitizeFilePart(string input)
    {
        var chars = input.Where(c => char.IsLetterOrDigit(c) || c == '-' || c == '_').ToArray();
        return chars.Length > 0 ? new string(chars) : "CONTACT";
    }
}
