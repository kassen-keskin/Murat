# İlkTemas — Yazarkasa Müşteri İlk Temas, QR, Fotoğraf & JTL-Wawi Sistemi

Yazarkasa satış ve servis süreçlerinde müşterilerin dükkana ilk geldiği anda hızlıca kayıt altına alınması, benzersiz QR kodun WhatsApp ile paylaşılması, kasa teslimatında QR okutarak müşterinin fotoğrafı ve bilgilerinin anında görüntülenmesi ve **JTL-Wawi 1.9/1.10+ REST API** üzerinden müşteri açılması için geliştirilmiş sistemdir.

---

## Proje Bileşenleri

1. **`backend/IlkTemas.Api`** — Ofisteki Windows sunucuda çalışan ASP.NET Core 6 Web API servisi (SQLite veritabanı + fotoğraf deposu + DSGVO otomatik fotoğraf temizleyici + JTL-Wawi 1.9/1.10+ REST API istemcisi).
2. **`mobile/ilktemas_app`** — Şirket telefonu (**Personel Modu**) ve ileride müşteri tableti (**PIN korumalı Kiosk Modu**) için tek Flutter APK uygulaması.

---

## 1. Ofis Sunucusu (Backend) Kurulumu

### Hızlı Çalıştırma
```powershell
cd backend\IlkTemas.Api
dotnet run
```
Sunucu varsayılan olarak `http://0.0.0.0:5050` adresinde açılır.
Tarayıcıdan `http://localhost:5050/swagger` adresine girerek tüm API uç noktalarını test edebilirsiniz.

### Önemli Ayarlar (`backend/IlkTemas.Api/appsettings.json`)
Canlıya almadan önce mutlaka değiştirin:
- `IlkTemas.ApiKey`: Personel telefonlarının kullanacağı gizli anahtar.
- `IlkTemas.KioskApiKey`: Müşteri tabletinin kullanacağı yazma-yetkili (salt-kayıt) gizli anahtar.
- `IlkTemas.PhotoRetentionDaysAfterDelivery`: Kasa tesliminden kaç gün sonra müşteri fotoğrafının DSGVO kapsamında otomatik silineceği (varsayılan `30`).

### JTL-Wawi 1.9 / 1.10+ REST API Bağlantısı
`appsettings.json` içindeki `JtlWawi` bölümünü kendi ofis JTL-Wawi API bilgilerinize göre doldurun:
```json
"JtlWawi": {
  "Enabled": true,
  "BaseUrl": "http://192.168.1.10:5883",
  "ApiKey": "JTL_WAWI_APP_TOKENINIZ",
  "AppId": "ilktemas-pos",
  "AppVersion": "1.0.0",
  "CustomerEndpoint": "/api/eazybusiness/v1/customers",
  "DefaultLanguageIso": "DE",
  "DefaultCustomerGroupId": 1
}
```
> JTL-Wawi API henüz aktif edilmemişse `Enabled: false` olarak bırakabilirsiniz; QR, fotoğraf, WhatsApp ve teslimat özellikleri JTL olmadan da tam çalışır.

### Windows Service Olarak Kurulum (Ofis Sunucusu)
```powershell
dotnet publish backend\IlkTemas.Api\IlkTemas.Api.csproj -c Release -o C:\Services\IlkTemasApi
sc.exe create IlkTemasApi binPath="C:\Services\IlkTemasApi\IlkTemas.Api.exe" start=auto
sc.exe start IlkTemasApi
```
Windows Güvenlik Duvarı'nda (Firewall) **TCP 5050** portuna yalnızca yerel ofis ağı (Private Network) için izin verin.

---

## 2. Android APK Derleme (`mobile/ilktemas_app`)

Bu bilgisayarda Flutter SDK henüz kurulu olmadığı için APK derleme aşamasında:

1. [Flutter SDK](https://docs.flutter.dev/get-started/install/windows/mobile) ve Android Studio (Android SDK) kurulumunu yapın.
2. Proje dizininde Android platform dosyalarını oluşturun ve paketleri indirin:
   ```powershell
   cd mobile\ilktemas_app
   flutter create . --platforms=android
   flutter pub get
   ```
3. `android/app/src/main/AndroidManifest.xml` içine şu izinlerin (ve ofis içi HTTP kullanımı için `usesCleartextTraffic="true"` ayarının) eklendiğinden emin olun:
   ```xml
   <uses-permission android:name="android.permission.INTERNET" />
   <uses-permission android:name="android.permission.CAMERA" />
   ```
   `<application ... android:usesCleartextTraffic="true">`
4. Release APK çıktısını alın:
   ```powershell
   flutter build apk --release
   ```
   Oluşan APK dosyası: `mobile\ilktemas_app\build\app\outputs\flutter-apk\app-release.apk`

---

## 3. Uygulama İlk Kurulumu (Şirket Telefonu)
1. APK'yı şirket telefonuna kurup açın.
2. Sağ üstteki **Ayarlar (⚙)** simgesine dokunun.
3. Ofis sunucusunun yerel IP adresini (ör. `http://192.168.1.100:5050`) ve `appsettings.json` içindeki `ApiKey` değerini girin.
4. **"Sunucu Bağlantısını Test Et"** butonuna basıp bağlantıyı doğrulayın ve kaydedin.
