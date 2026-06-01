# Protocol #10 — Logging & Privacy Protocol

Logging & Privacy Protocol, Instagram Studio'nun hangi verileri kaydedebileceğini, hangi verileri asla kaydetmeyeceğini, logların kimler tarafından okunabileceğini, ne kadar saklanacağını ve sızıntı riskinin nasıl azaltılacağını tanımlar.

Bu protokol Dispatcher Kernel, Manager, Artist, Caption/Hashtag, Executor, Approval ve Incident akışları için bağlayıcıdır.

Durum: **v1.0 — kapanış yapılmış aktif protokol**

## 1. Ana İlke

```text
Logs are for accountability, not surveillance.
Store enough to act and audit. Never store enough to harm.
```

Logların amacı:

- sistem davranışını denetlemek
- hata ayıklamak
- güvenlik olaylarını incelemek
- state transition kanıtı tutmak
- Operator'nin sistemi anlayabilmesini sağlamak

Logların amacı değildir:

- kullanıcıların özel konuşmalarını arşivlemek
- secret/key/token saklamak
- gereksiz kişisel veri toplamak
- ajanlara ihtiyaç duymadıkları context'i vermek

## 2. Veri Sınıflandırma Matrisi

### PUBLIC

Örnekler:

- yayınlanmış post
- public caption
- public hashtag
- public story/reel asset

Saklama:

```text
Portfolio/archive olarak tutulabilir; Operator silerse veya proje politikası değişirse kaldırılır.
```

Erişim:

```text
Public yüzeyde herkes; local archive erişimi Operator/Kernel policy'ye bağlı.
```

### INTERNAL

Örnekler:

- job id
- state transition
- decision log
- resource guard sonucu
- approval status
- fingerprint
- checksum

Saklama:

```text
Default audit retention: 30 gün
Runtime/success logs: 7 gün
```

Erişim:

```text
Least privilege. Dispatcher/Kernel full audit; worker agents only job-local context.
```

### PERSONAL

Örnekler:

- kullanıcı DM içeriği
- kullanıcı adı/handle
- message id
- requester id hash
- e-posta/telefon/adres gibi kişisel veri

Saklama:

```text
Sanitized only. Raw DM transient olmalı; normal durumda en geç 24 saat içinde purge.
```

Erişim:

```text
Manager ve Dispatcher minimum gerekli scope ile. Artist/Caption/Executor ham kişisel veri görmez.
```

### SECRET

Örnekler:

- API key
- HMAC approval signing secret
- password
- bearer token
- session cookie
- OAuth token
- private credential

Saklama:

```text
ASLA LOGLANMAZ.
```

Erişim:

```text
Sadece ilgili process/env/local secret store. Job JSON, audit log, protocol dosyası veya metadata içine yazılmaz.
```

## 3. Audit Trail Standardı

Dispatcher Kernel her önemli olayı audit trail'e yazar.

Zorunlu alanlar:

```json
{
  "timestamp": "2026-05-08T23:37:00+03:00",
  "event": "state_transition",
  "job_id": "ST-20260508-001",
  "agent_id": "dispatcher",
  "state_from": "pending",
  "state_to": "processing",
  "status_code": "ok",
  "action_summary": "Job moved after validation and lock acquisition."
}
```

Kritik kural:

```text
Action summary içinde ham DM, secret veya gereksiz kişisel veri bulunamaz.
```

Kötü:

```text
User said: My password is 123
```

İyi:

```text
User submitted request triage; sanitized summary created.
```

## 4. Audit Event Türleri

Minimum event türleri:

- `state_transition`
- `agent_dispatch`
- `resource_guard`
- `validation`
- `fingerprint`
- `duplicate_detected`
- `quarantine`
- `approval_requested`
- `approval_granted`
- `approval_rejected`
- `approval_revoked`
- `public_action_denied`
- `incident_opened`
- `incident_resolved`
- `manual_override`
- `manual_intervention`
- `retry`
- `cleanup_purge`

Her event log scrubber'dan geçmelidir.

## 5. Ham DM ve Sanitization

Kullanıcılardan gelen ham mesajlar untrusted ve personal data kabul edilir.

Akış:

```text
Raw DM/comment → Manager transient read → Sanitization → JQP sanitized brief → Raw purge
```

Manager:

- mesajı okur
- niyetini sınıflandırır
- güvenlik taraması yapar
- sanitized summary/brief çıkarır

Sanitization temizler veya maskeler:

- e-posta
- telefon
- adres
- ödeme bilgisi
- şifre benzeri diziler
- token/key benzeri diziler
- gereksiz özel konuşma detayı

JQP'ye giren veri:

```text
raw message değil, sanitized brief/summary
```

Raw purge kuralı:

```text
Normal raw DM kalıcı tutulmaz; tutulduysa en geç 24 saat içinde purge edilir.
```

İstisnalar:

- incident
- saldırı/prompt injection analizi
- commission dispute
- Operator'nin manuel saklama kararı

Bu istisnalarda veri quarantine/sensitive retention kapsamına girer.

## 6. Log Scrubber Standardı

Log yazılmadan önce scrubber çalışır.

Redakte edilecek örnekler:

```text
API keys
Bearer tokens
Authorization headers
password=...
token=...
secret=...
sk-...
HMAC secrets
session cookies
email addresses
phone numbers
address-like strings
payment/card info
private URLs with tokens
```

Yerine:

```text
[REDACTED_SECRET]
[REDACTED_PERSONAL]
[REDACTED_TOKEN]
```

Scrubber başarısız olursa:

```text
Do not write the log line. Send sanitized failure event instead.
```

## 7. Secret & Env Isolation

Secret'lar yalnızca env veya local secret file içinde tutulur.

Kural:

```text
No secrets in protocol files.
No secrets in job JSON.
No secrets in audit logs.
No secrets in image metadata.
No secrets in error tracebacks.
```

Örnek secret kaynakları:

```text
APPROVAL_SIGNING_SECRET
Instagram/API credentials
Auto1111 auth if any
OAuth/session tokens
```

Secret yanlışlıkla tespit edilirse:

```text
redact → incident note → rotate secret if needed
```

## 8. Access Control / Least Privilege

Ajanlar sadece ihtiyaç duydukları veriyi görür.

### Dispatcher / Kernel

Erişim:

- full audit metadata
- job state
- fingerprint/checksum
- approval fields
- sanitized brief
- quarantine metadata

Raw DM yalnızca gerekli transient/sensitive scope ile.

### Manager

Erişim:

- raw DM transient processing
- sanitized summary
- triage metadata

Manager raw DM'i kalıcı loglamaz.

### Artist

Erişim:

- sanitized brief
- visual direction
- safety level
- allowed model/LoRA info

Artist kullanıcı adı, ham DM, ödeme bilgisi veya secret görmez.

### Caption/Hashtag Agent

Erişim:

- sanitized caption context
- posting surface
- language/tone rules

Ham DM veya personal details yok.

### Executor

Erişim:

- publish packet
- asset path
- caption/hashtags
- valid approval/signature
- posting target

Executor gereksiz triage/raw data görmez.

### Operator

Local full owner access. Ancak sistem yine de secret'ları loga yazmamalıdır.

## 9. Quarantine & Incident Logs

Quarantine, güvenlik analizi içindir; failed klasöründen farklıdır.

Quarantine saklayabilir:

- job id
- timestamp
- source type
- requester id hash
- sanitized summary
- security flags
- matched attack pattern
- fingerprint
- relevant metadata

Raw payload saklama kuralı:

```text
Only if required for attack analysis, access-restricted, marked sensitive, and not exposed to worker agents.
```

IP gibi çok hassas metadata:

```text
Varsa bile yalnızca gerekli güvenlik analizi için tutulur; normal job loglarına girmez.
```

Quarantine retention:

```text
Manual Operator decision.
```

Quarantine'dan release/delete/archive işlemi audit log'a yazılır.

## 10. Debug Logs

Debug mode geçici olmalıdır.

Kural:

```text
Debug mode must not stay permanently enabled.
```

Retention:

```text
DEBUG logs: 24-72h max
```

Debug loglarda bile secret/personal scrubber çalışır.

Debug işi bitince cleanup yapılır ve audit'e `cleanup_purge` event'i yazılır.

## 11. Metadata Privacy — Görsel Gizliliği

Public görseller dışarı çıkmadan önce metadata temizlenir.

Executor public export öncesi:

- EXIF temizler
- GPS/device metadata temizler
- prompt metadata temizler
- seed metadata temizler
- local path/user path temizler
- model/backend private info temizler

Prompt/seed/privacy kuralı:

```text
Prompt and seed are not embedded in public image files.
```

Prompt/seed nerede tutulabilir:

```text
archived job sidecar JSON
Operator-accessible local archive
```

Public asset:

```text
clean export copy
```

Archive asset:

```text
may retain generation metadata if sanitized
```

## 12. Retention Policy

Varsayılan saklama süreleri:

| Veri Tipi | Süre | İşlem |
|---|---:|---|
| Runtime/success logs | 7 gün | purge |
| Audit trail | 30 gün | purge |
| Raw DM transient | max 24 saat | purge |
| Debug logs | 24-72 saat | purge |
| Draft images | 3 gün | purge |
| Generated winners/archive | Operator/proje kararı | archive or purge |
| Quarantine | manual Operator decision | hold/release/delete |
| Approval records | 90 gün veya ilgili iş bitene kadar | archive/purge |
| Commission records | Commission Protocol'e bağlı | ayrı policy |

Not:

```text
Secrets için en iyi silme yöntemi hiç yazmamaktır.
```

SSD üzerinde secure delete garanti olmayabilir; bu yüzden secret logging prevention birincil savunmadır.

## 13. Data Minimization

Her modül şu soruyu sormalıdır:

```text
Bu veriye bu işi yapmak için gerçekten ihtiyaç var mı?
```

Cevap hayırsa:

- loglama
- job JSON'a yazma
- agent'a gönderme
- metadata içine gömme

## 14. Public Action Privacy Gate

Executor public action öncesi şunları kontrol eder:

```text
asset metadata stripped
caption contains no personal data
hashtags safe
approval valid
no raw DM leakage
no local path leakage
no prompt/seed embedded in public file
```

Bu kontrollerden biri başarısızsa:

```text
public_action_denied
needs_review
```

## 15. Cleanup Jobs

Dispatcher periyodik cleanup job çalıştırabilir.

Cleanup kapsamı:

- expired runtime logs
- old debug logs
- raw transient files
- old draft images
- stale lock files, review ile

Cleanup işlemleri audit'e yazılır.

Cleanup asla şunları silmez:

- active jobs
- pending approval jobs
- quarantine without Operator decision
- commission records before policy allows
- current public assets

## 16. Incident Escalation

Şu durumlarda Incident Protocol tetiklenir:

- secret loga yazılmış olabilir
- raw personal data public asset/caption'a sızmış olabilir
- approval signing secret exposed olabilir
- quarantine payload worker agent tarafından okunmuş olabilir
- public postta private metadata bulunmuş olabilir

İlk aksiyon:

```text
stop public action
enter review/lockdown if needed
notify Operator
preserve minimal evidence
redact/rotate/cleanup
```

## 17. Final Kural

```text
If a log line would be dangerous if leaked, do not write it.
If data is not needed for action, audit, or safety, do not store it.
```
