using System.Security.Cryptography;

namespace IlkTemas.Api.Services;

public static class PublicCodeGenerator
{
    // Unambiguous uppercase alphanumeric characters (no 0/O, 1/I/L)
    private const string Alphabet = "23456789ABCDEFGHJKMNPQRSTUVWXYZ";

    public static string Generate(string prefix = "IT", int length = 6)
    {
        var cleanPrefix = string.IsNullOrWhiteSpace(prefix) ? "IT" : prefix.Trim().ToUpperInvariant();
        Span<byte> bytes = stackalloc byte[length];
        RandomNumberGenerator.Fill(bytes);

        Span<char> chars = stackalloc char[length];
        for (int i = 0; i < length; i++)
        {
            chars[i] = Alphabet[bytes[i] % Alphabet.Length];
        }

        return $"{cleanPrefix}-{new string(chars)}";
    }
}
