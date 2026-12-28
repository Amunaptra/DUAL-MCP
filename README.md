# DUAL MCP 0.6.0 · Windows

DUAL, Codex, Claude Code ve Antigravity CLI arasında çalışan yerel bir MCP sunucusudur. Bir uygulamadan diğer iki ajana paralel danışabilir, kod incelemesi isteyebilir ve aynı proje klasöründeki çalışmaya başka bir uygulamadan devam edebilirsiniz.

[Windows paketini indir](releases/DUAL-MCP-Windows-0.6.0.zip?raw=true) · [SHA-256](releases/SHA256SUMS) · [Türkçe kullanım kılavuzu](OKU.txt)

## Kurulum

1. Açık görevleri bitirin ve üç uygulamayı kapatın. Önceki sürümün klasörünü geri dönüş için saklayın.
2. ZIP dosyasının tamamını yeni bir klasöre çıkarın. Normal kullanıcı olarak `KUR.cmd` dosyasını çalıştırın. Kurulum eksik komut satırı araçları için WinGet kullanabilir.
3. Üç ayrı `KAYIT OK` satırında 30 araç göründüğünü kontrol edin. Her sağlayıcı için kendi hesabınızla oturum açın.
4. Uygulamaları yeniden açın. `dual_health` ile sürümü ve depolamayı kontrol edin. Bu kontrol hesap girişini ve kotayı sınamaz.

## İlk deneme

Aynı Windows hesabında aynı proje klasörünü açın ve şu isteği gönderin.

> Açık klasörün proje kimliğini dual_project ile bul. Ortak kayıtları dual_context ile oku. Dosya değiştirmeden kaldığımız yeri özetle.

Yeni bir çalışma başlatırken aynı proje kimliğini kullanın. Kontrollü modda yamayı geçici kopyada sınamayı ve uygulamadan önce farkı incelemeyi isteyin.

## Test ve kaldırma

- `TEST.cmd` ile yerel testleri çalıştırın. Bunlar canlı sağlayıcı erişimini doğrulamaz.
- `KONTROL.cmd` ile kurulum durumunu kontrol edin.
- `KALDIR.cmd` MCP kaydını kaldırır. Konuşma ve proje notlarını korur.

## Verilerinizi koruyun

Danışma sırasında gönderdiğiniz metin ve kod parçaları ilgili sağlayıcıya iletilebilir. Parola, anahtar ve hassas verileri paylaşmayın. Yerel konuşma kayıtlarını ve `%LOCALAPPDATA%\DUAL-MCP` dizinini herkese açık depolara eklemeyin.
