# Vesper OS Operator Console

Bu dosya Operator'nin Vesper OS ile nereden konuşacağını ve approval gate'e düşen işleri nerede göreceğini tanımlar.

Durum: **v0.3 — local CLI cockpit + Telegram Vesper Inbox bot aktif; read-only doğal dil desteği var**

## Ana İlke

```text
Vesper Inbox is an operator terminal, not an autonomous agent.
```

Telegram botu bant dışı yönetim kanalıdır. Instagram DM/comment trafiği spam, prompt injection veya rate-limit baskısı altında olsa bile operator channel ayrı kalır.

## Ana Kokpit

Temel operator cockpit'i hâlâ proje kökündeki CLI'dır:

```bash
cd /path/to/instagram_studio
python3 vesperctl.py approvals
```

Bu komut `queue/needs_approval/` altındaki işleri Operator inbox'ı olarak listeler.

## Approval Inbox

Approval bekleyen işler burada durur:

```text
queue/needs_approval/
```

Kernel bir işin public action, posting, scheduling, DM/comment reply, veya insan onayı isteyen başka bir aşamaya geçeceğini görürse geçerli imzalı approval yoksa işi buraya taşır.

## CLI Komutları

### Bekleyen onayları listele

```bash
python3 vesperctl.py approvals
```

Alias:

```bash
python3 vesperctl.py inbox
```

### Bir işi incele

```bash
python3 vesperctl.py show JOB_ID
```

Bu çıktı şunları gösterir:

- job state/path
- risk/next action
- fingerprint
- sanitized brief
- caption/posting alanları varsa onlar
- mevcut approval durumu ve signature check sonucu

### Onayla

```bash
python3 vesperctl.py approve JOB_ID
```

Varsayılan scope `one_job` olur. İstenirse scope/reason/expiry verilebilir:

```bash
python3 vesperctl.py approve JOB_ID --scope one_post --reason "looks good" --expires-at "2026-05-10T23:59:00+03:00"
```

Onay akışı:

1. Approval payload HMAC-SHA256 ile imzalanır.
2. Job `queue/pending/` altına geri döner.
3. Dispatcher sonraki tick'te signature doğrulamasından geçirir.

### Reddet

```bash
python3 vesperctl.py reject JOB_ID --reason "caption değişsin"
```

Red edilen iş `queue/needs_review/` altına taşınır ve public action'a ilerlemez.

## Telegram Vesper Inbox Bot

Bot dosyası:

```text
vesper_inbox_bot.py
```

Başlatma:

```bash
cd /path/to/instagram_studio
export VESPER_INBOX_BOT_TOKEN="<BotFather token>"
export VESPER_INBOX_TELEGRAM_ALLOWLIST="1266873025"
python3 vesper_inbox_bot.py
```

Konfigürasyonu test etmek için:

```bash
python3 vesper_inbox_bot.py --once
```

Telegram komutları:

```text
/inbox
/approvals
/show JOB_ID
/approve JOB_ID
/reject JOB_ID sebep
/status
/help
```

Doğal dil desteği sadece read-only işlemler içindir:

```text
inbox göster
bekleyen onaylar
durum
yardım
JOB_ID göster
show JOB_ID
```

Güvenlik kuralı: approval/rejection gibi state değiştiren işlemler doğal dille alınmaz. Bunlar açık `/approve JOB_ID` veya `/reject JOB_ID sebep` komutu ister.

## Güvenlik Sınırları

- `approved: true` gibi düz alanlara güvenilmez.
- Public action için geçerli HMAC imzası gerekir.
- Secret proje/mount içinde değil, workspace secret dosyasında tutulur:

```text
~/.config/instagram-studio/secrets/instagram_studio_approval_signing_secret
```

- Onay job fingerprint'e bağlanır.
- Job içeriği değişirse eski approval geçersiz sayılır.
- Telegram bot doğrudan `queue/` dosyalarını yazmaz.
- Telegram bot doğrudan `dispatcher.approval_gate` import edip yetki kullanmaz.
- Telegram bot sadece `vesperctl.py` çağırır.
- Doğal dil parser'ı yalnızca read-only `approvals`, `show`, `status`, `help` yollarına bağlanır.
- Onay/red için doğal dil reddedilir; açık `/approve` veya `/reject` komutu gerekir.
- `vesperctl.py` shell ile değil argüman listesiyle çağrılır; command injection yüzeyi azaltılır.
- JOB_ID regex ile sınırlandırılır; path traversal reddedilir.
- Telegram allowlist dışındaki sender'lara cevap verilmez. Botun varlığı ifşa edilmez.

## Mimari

```text
Telegram Bot
   ↓ allowlist + command parser
Vesper Inbox Bridge
   ↓ subprocess arg list, no shell
vesperctl.py
   ↓ approval_gate.py
queue/needs_approval → queue/pending / queue/needs_review
   ↓
Dispatcher Kernel
```

## Sonraki Arayüzler

1. **Systemd user service:** botun otomatik başlaması ve loglanması.
2. **Notification mode:** yeni approval düşünce Telegram'a pasif bildirim.
3. **TUI:** terminal içinde daha görsel approval paneli.
4. **Web dashboard:** local-only küçük panel.

Önerilen sıra: bot token alındıktan sonra systemd user service + notification mode.
