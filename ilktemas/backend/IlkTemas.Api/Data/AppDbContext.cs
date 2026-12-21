using IlkTemas.Api.Models;
using Microsoft.EntityFrameworkCore;

namespace IlkTemas.Api.Data;

public class AppDbContext : DbContext
{
    public AppDbContext(DbContextOptions<AppDbContext> options) : base(options)
    {
    }

    public DbSet<ContactRecord> Contacts => Set<ContactRecord>();

    protected override void OnModelCreating(ModelBuilder modelBuilder)
    {
        base.OnModelCreating(modelBuilder);

        modelBuilder.Entity<ContactRecord>(entity =>
        {
            entity.HasIndex(c => c.PublicCode).IsUnique();
            entity.HasIndex(c => c.JtlCustomerNumber);
            entity.HasIndex(c => c.CreatedAtUtc);
            entity.HasIndex(c => c.Status);
        });
    }
}
