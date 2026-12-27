# BIST 30 Günlük Teknik Tarama Ajanı

Bu modül mevcut sanal işlem kodlarından ayrı çalışır. **Gerçek veya sanal emir göndermez.** BIST 30 hisselerini günlük tarar, teknik göstergeleri hesaplar ve rapor üretir.

## Kapsam
- RSI (14), EMA 20/50, MACD (12/26/9)
- 20 günlük ortalamaya göre hacim oranı
- Son 60 işlem gününün destek/direnç aralığı
- Fibonacci %23,6 / %38,2 / %50 / %61,8 seviyeleri
- 0–5 arası teknik izleme puanı ve aşırı ısınma uyarısı
- GitHub Actions günlük raporu; isteğe bağlı Telegram bildirimi

## Endeks listesi
config.json içinde Borsa İstanbul'un 1 Ekim–31 Aralık 2026 dönemi için doğrulanmış 30 paylık liste bulunur. 2027 ilk çeyrek listesi henüz bu projeye eklenmedi. Yeni dönem resmi duyurusu yayımlandığında config.json güncellenene kadar ajan güvenli biçimde durur; tahmini listeyle tarama yapmaz.

## Çalıştırma
Python 3.10 veya üzeri yeterlidir; harici Python paketi gerekmez.
python bist30_agent/agent.py

GitHub Actions içinden **BIST30 günlük analiz** iş akışı manuel de çalıştırılabilir.

## Telegram bildirimi (isteğe bağlı)
GitHub deposunda Settings → Secrets and variables → Actions bölümüne şu iki Repository Secret eklenir:
- TELEGRAM_BOT_TOKEN: Telegram bot token'ı
- TELEGRAM_CHAT_ID: bildirimin gönderileceği sohbet kimliği

Bu değerler eklenmezse rapor GitHub Actions özetinde görünür; Telegram mesajı gönderilmez.

## Veri ve sınırlamalar
Fiyat/geçmiş verileri Yahoo Finance Chart API üzerinden .IS sembolüyle alınır. Veri gecikmesi, eksik bar veya sağlayıcı kısıtlaması olabilir. Rapor kapanış fiyatını garanti etmez. Teknik göstergeler olasılık/izleme aracıdır; kesin sinyal, getiri garantisi veya yatırım tavsiyesi değildir. Kod otomatik emir iletmez.
