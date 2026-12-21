namespace IlkTemas.Api.Options;

public class IlkTemasOptions
{
    public const string SectionName = "IlkTemas";

    public string ApiKey { get; set; } = "CHANGE_ME_OFFICE_SECRET_KEY";
    public string KioskApiKey { get; set; } = "CHANGE_ME_KIOSK_SECRET_KEY";
    public string DatabasePath { get; set; } = "storage/ilktemas.db";
    public string PhotoStoragePath { get; set; } = "storage/photos";
    public int MaxPhotoSizeMb { get; set; } = 10;
    public int PhotoRetentionDaysAfterDelivery { get; set; } = 30;
    public string QrPrefix { get; set; } = "ILKTEMAS:";
    public string CodePrefix { get; set; } = "IT";
}

public class JtlWawiOptions
{
    public const string SectionName = "JtlWawi";

    public bool Enabled { get; set; } = false;
    public string BaseUrl { get; set; } = "http://localhost:5883";
    public string ApiKey { get; set; } = string.Empty;
    public string AppId { get; set; } = "ilktemas-pos";
    public string AppVersion { get; set; } = "1.0.0";
    public string CustomerEndpoint { get; set; } = "/api/eazybusiness/v1/customers";
    public string DefaultLanguageIso { get; set; } = "DE";
    public int DefaultCustomerGroupId { get; set; } = 1;
    public int TimeoutSeconds { get; set; } = 15;
}

public class JtlAmeiseOptions
{
    public const string SectionName = "JtlAmeise";

    public bool Enabled { get; set; } = false;
    public string AmeiseExePath { get; set; } = @"D:\Program Files\JTL-Software\JTL-Wawi\JTL-wawi-ameise.exe";
    public string SqlServer { get; set; } = "localhost";
    public string Database { get; set; } = "Mandant_1";
    public string SqlUser { get; set; } = "sa";
    public string SqlPassword { get; set; } = string.Empty;
    public string TemplateId { get; set; } = "IMP1";
    public int TimeoutSeconds { get; set; } = 60;
}

public class JtlCsvExportOptions
{
    public const string SectionName = "JtlCsvExport";

    public bool Enabled { get; set; } = true;
    public string ExportFolder { get; set; } = @"D:\JTL-Import";
    public string SingleBatchFileName { get; set; } = "ilktemas_neue_kunden.csv";
    public bool AlsoCreateIndividualFiles { get; set; } = true;
}

public class JtlSqlDirectOptions
{
    public const string SectionName = "JtlSqlDirect";

    public bool Enabled { get; set; } = false;
    public string SqlServer { get; set; } = "192.168.178.172,1433";
    public string Database { get; set; } = "Mandant_1";
    public string SqlUser { get; set; } = "sa";
    public string SqlPassword { get; set; } = string.Empty;
    public int DefaultCustomerGroupId { get; set; } = 1;
    public int DefaultLanguageId { get; set; } = 1;
    public int DefaultPaymentMethodId { get; set; } = 9;
    public int DefaultCustomerCategoryId { get; set; } = 17;
}
