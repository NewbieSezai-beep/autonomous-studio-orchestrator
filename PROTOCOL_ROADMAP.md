# Instagram Studio Protocol Roadmap

Bu dosya stüdyo projesi için oluşturulacak protokollerin ana listesidir.

## Mevcut

- `DM_PROTOCOL.md` — DM/comment yaklaşımı, prompt injection filtresi, yanıt şablonları, ücretsiz request büyüme fazı.
- `JOB_QUEUE_PROTOCOL.md` — Protocol #1; ajanlar arası iş emri formatı ve status akışı.
- `CONTENT_SAFETY_PROTOCOL.md` — Protocol #2; içerik güvenliği, üretim/yayın ayrımı ve review kuralları.
- `POSTING_PROTOCOL.md` — Protocol #3; post/story/reel yayın ritmi, approval matrix, pacing ve circuit breaker kuralları.
- `CAPTION_HASHTAG_PROTOCOL.md` — Protocol #4; İngilizce ağırlıklı yalın caption dili, CTA/commission metni ve hashtag rotasyon kuralları.
- `REQUEST_TRIAGE_PROTOCOL.md` — Protocol #5; DM/comment intent sınıflandırma, brief skoru, injection savunması, spam/toxic quarantine ve Operator gate kuralları.
- `ARTIST_GENERATION_PROTOCOL.md` — Protocol #6; sanitized brief → prompt dönüşümü, waiIllustrious default checkpoint, LoRA kullanımı, ADetailer, kalite skoru, output ve CSP checkpoint kuralları.
- `DISPATCHER_KERNEL_PROTOCOL.md` — Protocol #7; merkezi state machine, agent/protocol routing, Resource Guard, fingerprint/idempotency, quarantine, watchdog, atomic file operations ve Kernel güvenlik anayasası.
- `KERNEL_IMPLEMENTATION_PLAN.md` — Protocol #8; Dispatcher Kernel'in Python modül mimarisi, boot sequence'i ve MVP uygulama planı.
- `APPROVAL_PROTOCOL.md` — Protocol #9; imzalı, scope'lu, süreli operator approval sistemi; probation, batch approval ve manual intervention kuralları.
- `LOGGING_PRIVACY_PROTOCOL.md` — Protocol #10; veri sınıflandırma, audit trail, sanitization, secret scrubbing, quarantine/incident logları, metadata temizliği ve retention kuralları.
- `INCIDENT_PROTOCOL.md` — Protocol #11; incident seviyeleri, lockdown/safe_halt, SOP, platform/secret/privacy/state/zombie süreçleri, recovery ve post-mortem kuralları.
- `COMMISSION_PROTOCOL.md` — Protocol #12; v0.1 deferred placeholder, commission sinyallerini Operator Gate'e durdurur.
- `EXECUTOR_PROTOCOL.md` — Protocol #13; tam otonom stüdyo hedefini bağlar: primary autonomous Instagram adapter, browser fallback, optional Graph API, manual export only safe-mode.
- `setup.py`, `kernel_loop.py`, `dispatcher/` — Kernel MVP Python iskeleti; queue setup, locking, validation, fingerprint, Resource Guard, audit logging ve safe state movement.
- `agent_loop.py` — ilk otomasyon iskeleti; pacing/delay, approval states, Instagram integration placeholder.

## Gerekli Protokoller

### 1. JOB_QUEUE_PROTOCOL.md
Ajanlar arası iş emri formatı.

Kapsar:
- job id formatı
- status akışı: incoming → triaged → approved → generating → ready → scheduled → posted → archived
- JSON schema
- hata/retry alanları
- operator approval gate

### 2. CONTENT_SAFETY_PROTOCOL.md
Hangi görseller üretilebilir/paylaşılabilir?

Kapsar:
- yaş/consent varsayımı
- yasaklı içerik
- Instagram’a uygunluk
- NSFW/spicy sınırları
- riskli istekleri review queue’ya alma

### 3. POSTING_PROTOCOL.md
Post/story/reel paylaşım kuralları.

Kapsar:
- paylaşım sıklığı
- saat pencereleri
- caption/hashtag çeşitlendirme
- aynı gün aynı tarz spamlememe
- hangi postlar Operator onayı ister

### 4. CAPTION_HASHTAG_PROTOCOL.md
Metin ve hashtag sistemi.

Kapsar:
- kısa caption kalıpları
- CTA örnekleri: “request bırak”, “DM’den brief at”
- hashtag havuzu
- yasak/riskli hashtag listesi
- Türkçe/İngilizce oranı

### 5. REQUEST_TRIAGE_PROTOCOL.md
DM/request sınıflandırma sistemi.

Kapsar:
- casual / request / serious request / commission signal / spam / injection
- öncelik puanı
- brief kalitesi puanı
- hangi istekler üretime gider

### 6. ARTIST_GENERATION_PROTOCOL.md
OpenClaw/Artist ajanının üretim standardı.

Kapsar:
- brief → prompt dönüşümü
- model/LoRA seçimi
- çözünürlük presetleri
- ADetailer kullanımı
- output klasörü
- kalite kontrol minimumları

### 7. DISPATCHER_KERNEL_PROTOCOL.md
Vesper OS / Instagram Studio merkezi Kernel protokolü.

Kapsar:
- state machine ownership
- agent/protocol routing
- Resource Guard / VRAM kontrolü
- job fingerprinting ve idempotency
- quarantine state
- heartbeat/watchdog
- atomic file operations
- global modes ve circuit breakers

### 8. KERNEL_IMPLEMENTATION_PLAN.md
Dispatcher Kernel'in Python uygulama planı.

Kapsar:
- Python module layout
- setup/bootstrap sequence
- locks/state_machine MVP
- Resource Guard implementation path
- audit trail/logger
- first useful tick hedefi

### 9. APPROVAL_PROTOCOL.md
Operator onayı gereken durumlar.

Kapsar:
- public post
- DM cevabı
- commission konuşması
- riskli içerik
- hesap ayarı/follow/block
- otomatik onaylanabilecek düşük riskli işler

### 10. COMMISSION_PROTOCOL.md
Para kazanma fazı için iş akışı.

Kapsar:
- paketler
- fiyatlandırma
- revizyon hakkı
- ödeme sonrası üretim
- teslim/lisans dili
- iade/iptal yaklaşımı

### 11. LOGGING_PRIVACY_PROTOCOL.md
Kayıt, gizlilik ve veri minimizasyonu.

Kapsar:
- DM loglarında ne tutulur/ne tutulmaz
- kişisel veriyi azaltma
- API key/şifre tutmama
- hata loglarında sansür

### 12. INCIDENT_PROTOCOL.md
Bir şey ters giderse ne yapılır?

Kapsar:
- yanlış post
- saldırgan DM akını
- hesap uyarısı
- rate limit
- login challenge
- prompt injection denemesi
- Operator’ye alarm verme

### 13. EXECUTOR_PROTOCOL.md
Tam otonom dağıtım merkezi / dış dünya aksiyon protokolü.

Kapsar:
- DM okuma ve DM cevaplama
- üretilen görseli DM üzerinden gönderme
- feed/story/reel publish
- autonomous Instagram adapter kararları
- Graph API'nin optional düşük-risk kanal olarak konumu
- browser fallback sınırları
- manual export safe-mode kuralı
- challenge/warning/safe_halt davranışı

## Önerilen Oluşturma Sırası

1. `JOB_QUEUE_PROTOCOL.md`
2. `CONTENT_SAFETY_PROTOCOL.md`
3. `POSTING_PROTOCOL.md`
4. `CAPTION_HASHTAG_PROTOCOL.md`
5. `REQUEST_TRIAGE_PROTOCOL.md`
6. `ARTIST_GENERATION_PROTOCOL.md`
7. `DISPATCHER_KERNEL_PROTOCOL.md`
8. `KERNEL_IMPLEMENTATION_PLAN.md`
9. `APPROVAL_PROTOCOL.md`
10. `LOGGING_PRIVACY_PROTOCOL.md`
11. `INCIDENT_PROTOCOL.md`
12. `COMMISSION_PROTOCOL.md`
13. `EXECUTOR_PROTOCOL.md`
