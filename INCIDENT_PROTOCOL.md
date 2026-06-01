# Protocol #11 — Incident Protocol

Incident Protocol, Instagram Studio içinde bir hata, saldırı, platform uyarısı, privacy leak, secret leak, state corruption veya public action riski oluştuğunda sistemin nasıl duracağını, kanıtı nasıl koruyacağını, Operator'ye nasıl haber vereceğini ve güvenli şekilde nasıl toparlanacağını tanımlar.

Bu protokol Dispatcher Kernel, Executor, Manager, Artist, Approval, Logging/Privacy ve Posting akışları için bağlayıcıdır.

Durum: **v1.0 — kapanış yapılmış aktif protokol**

## 1. Ana İlke

```text
Stop first. Preserve evidence. Notify Operator. Recover safely.
```

Incident anında hız ikinci plandadır.

```text
During incidents, speed is secondary. Containment comes first.
```

Amaç:

- zararı büyütmemek
- public action'ı durdurmak
- sistemi güvenli moda almak
- minimal ama yeterli kanıtı korumak
- Operator'ye doğru seviyede haber vermek
- aynı hatanın tekrarlanmasını önlemek

## 2. Incident Seviyeleri

### LOW

Tekil job hatası veya düşük riskli teknik sorun.

Örnekler:

- Artist tekil generation fail
- caption validation fail
- tek job JSON schema hatası
- tek asset kalite sorunu
- bir job'ın timeout olması

Sistem modu:

```text
normal
job marked failed / needs_review
```

Operator bildirimi:

```text
günlük rapor veya audit log
```

### MEDIUM

Pipeline sağlığını etkileyen ama henüz doğrudan account/security krizi olmayan sorun.

Örnekler:

- 3+ ardışık job hatası
- 429 rate limit
- repeated validation fail
- repeated prompt injection attempt
- Resource Guard sürekli BLOCKED
- approval signature mismatch, public action denenmeden yakalandıysa

Sistem modu:

```text
review
queue public actions paused for affected area
```

Operator bildirimi:

```text
Telegram/Discord/push notification
```

### HIGH

Public/account/platform riski.

Örnekler:

- Instagram policy warning
- yanlış post/story/reel
- yanlış kişiye DM/public reply
- action block / suspicious login warning
- 403 auth/action/policy risk
- CSP hard fail public pipeline'a yaklaşmışsa
- coordinated attack veya successful bypass şüphesi

Sistem modu:

```text
lockdown
all public actions stop
```

Operator bildirimi:

```text
immediate alert
```

### CRITICAL

Secret, privacy, account integrity veya aktif saldırı krizi.

Örnekler:

- API key / HMAC secret / password loga sızmış olabilir
- private DM veya personal data public asset/caption'a sızmış olabilir
- approval signing secret exposed olabilir
- Kernel state corruption yaygın
- Executor impersonation/signed approval bypass şüphesi
- active compromise göstergesi

Sistem modu:

```text
safe_halt
public actions disabled
new dispatch stopped
manual Operator recovery required
```

Operator bildirimi:

```text
critical alert + manual acknowledgment required
```

SMS gibi ek kanallar opsiyoneldir; altyapı yoksa zorunlu değildir.

## 3. Sistem Modları

Incident Protocol şu Kernel modlarını kullanır:

```text
normal
review
lockdown
safe_halt
```

### normal

Düşük riskli sorunlarda sistem çalışmaya devam eder.

### review

Public action sınırlanır veya ilgili alan durdurulur. İç işler güvenli şekilde devam edebilir.

### lockdown

Tüm public action durur:

- post yok
- story yok
- reel yok
- DM send yok
- follow/block/report/delete yok
- external account action yok

### safe_halt

Kernel yeni iş dispatch etmez. Sadece evidence preservation, audit ve Operator recovery akışı kalır.

`safe_halt`, sistem ağını fiziksel olarak kapatmak anlamına gelmez.

Kural:

```text
Do not turn off machine/network automatically.
Close Executor/API action gates instead.
```

## 4. Incident ID ve Klasör Yapısı

Incident ID formatı:

```text
INC-YYYYMMDD-HHMMSS-###
```

Klasör:

```text
incidents/INC-YYYYMMDD-HHMMSS-###/
```

Önerilen içerik:

```text
incident_report.json
affected_jobs/
logs/
artifacts/
notes.md
```

Logging/Privacy Protocol geçerlidir. Secret veya gereksiz personal data incident klasörüne kopyalanmaz.

## 5. Incident Report Format

Minimum rapor:

```json
{
  "incident_id": "INC-20260508-235100-001",
  "severity": "HIGH",
  "mode_set": "lockdown",
  "trigger": "instagram_policy_warning",
  "affected_jobs": ["ST-20260508-001"],
  "first_action": "public_actions_stopped",
  "external_action_disabled": true,
  "operator_notified": true,
  "recovery_required": true,
  "root_cause_hypothesis": "CSP visual check missed high-risk asset",
  "created_at": "2026-05-08T23:51:00+03:00"
}
```

## 6. HIGH / CRITICAL SOP

HIGH veya CRITICAL incident tetiklendiğinde Kernel şu sırayı uygular.

### 1. Freeze State

Aktif public action durdurulur.

```text
external_action_disabled = true
executor_network_gate = closed
```

Aktif processing job'lar güvenli şekilde dondurulur veya `needs_review` durumuna alınır.

### 2. Evidence Preservation

Minimal ama yeterli kanıt korunur:

- affected job JSON
- sanitized audit excerpts
- relevant logs
- asset checksumları
- approval records
- state transition history

RAM dump default yapılmaz.

```text
RAM dump default disabled.
Only operator explicit approval.
```

### 3. Circuit Breaker

Executor ve external action kapıları kapanır.

Sistem internetini kapatmak yerine kendi public API/action hattını keser.

### 4. Notification

Operator'ye şunlar bildirilir:

- severity
- incident id
- etkilenen job id'ler
- trigger
- alınan ilk aksiyon
- önerilen recovery adımı

### 5. Mode Lock

HIGH:

```text
mode = lockdown
```

CRITICAL:

```text
mode = safe_halt
```

Operator manuel recovery vermeden normal moda dönülmez.

## 7. Prompt Injection / Attack Senaryosu

Tespit kaynakları:

- Manager
- Validator
- Dispatcher
- log scrubber
- quarantine classifier

Tekil düşük etkili injection:

```text
quarantine job
risk flag requester hash
no reply or safe refusal
mode may remain normal
```

Tekrarlı/coordinated injection:

```text
MEDIUM or HIGH
review/lockdown
incident opened
```

Credential, impersonation veya agent manipulation denemesi:

```text
MEDIUM/HIGH depending on scope
quarantine
notify Operator
```

Block/report external action olduğu için otomatik yapılmaz; operator approval ister.

IP normalde mevcut değildir; varsa bile Logging/Privacy Protocol kapsamında sensitive metadata sayılır.

## 8. Instagram Policy Warning / Action Block

### 429 Rate Limit

Seviye:

```text
MEDIUM
```

Aksiyon:

- review mode
- cooldown
- public action pause
- affected jobs needs_review

### 403 Auth / Action / Policy Risk

Seviye:

```text
HIGH unless proven harmless
```

Aksiyon:

- lockdown
- notify Operator
- Executor stop
- affected job evidence preserve

### 400 Payload / Bad Request

Seviye:

```text
LOW or MEDIUM
```

Aksiyon:

- job failed/needs_review
- bug note
- repeated 400 → MEDIUM

### Platform Policy Warning

Seviye:

```text
HIGH
```

Aksiyon:

- lockdown
- CSP Incident Response
- no repost variants
- affected prompt/asset review

## 9. Wrong Post / Wrong Reply

Yanlış post/story/reel veya yanlış DM/public reply tespit edilirse:

Seviye:

```text
HIGH
```

Aksiyon:

- stop all public actions
- preserve job/post/caption/asset evidence
- notify Operator
- do not auto-delete unless prior protocol explicitly allows
- if Operator approves, unpublish/delete
- enter lockdown until recovery

Silme/delete public action olduğu için normalde operator approval ister. Platform/Privacy krizi çok açıksa ilgili protocol policy uygulanır.

## 10. Secret Leak Şüphesi

Tespit:

- log scrubber secret pattern buldu
- API key/HMAC secret logda göründü
- token public asset/caption/job JSON'a girmiş olabilir
- traceback credential içeriyor olabilir

Seviye:

```text
CRITICAL
```

Aksiyon:

- safe_halt
- public actions disabled
- preserve minimal evidence with redaction
- notify Operator
- mark affected logs sensitive
- rotate secrets before recovery

Secret rotasyonu operator tarafından yapılır. Kernel kendi başına secret değiştirmez.

## 11. Privacy Leak Şüphesi

Tespit:

- raw DM public caption'a sızdı
- kullanıcı adı/telefon/e-posta public asset veya logda gereksiz görünüyor
- image metadata local path/prompt/seed sızdırıyor

Seviye:

```text
HIGH or CRITICAL depending on exposure
```

Aksiyon:

- stop public actions
- quarantine affected assets/jobs
- notify Operator
- clean/re-export assets
- delete/unpublish only with operator approval or pre-approved emergency policy

## 12. Approval Signature Failure

İmza doğrulama başarısızsa:

Public action öncesi yakalandıysa:

```text
MEDIUM
needs_review
public_action_denied
```

Executor bypass/impersonation şüphesi varsa:

```text
HIGH or CRITICAL
lockdown/safe_halt
```

Her durumda:

- job ilerlemez
- audit log yazılır
- affected job review'a alınır

## 13. State Corruption / Checksum Fail

Tespit:

- job fingerprint mismatch
- asset checksum değişmiş
- expected state ile klasör uyumsuz
- lock corruption
- invalid transition

Seviye:

```text
MEDIUM by default
HIGH if public action risk exists
```

Aksiyon:

- affected job quarantine
- Dispatcher stops advancing that job
- repeated corruption → review/lockdown
- audit evidence preserved

## 14. Artist / Backend Zombie Process

Tespit:

- heartbeat yok
- no-progress threshold aşıldı
- VRAM stuck
- process responsive değil

Seviye:

```text
LOW or MEDIUM
```

Aksiyon sırası:

```text
soft cancel
graceful stop
terminate
SIGKILL only as last resort
job failed/needs_review
resource_guard refresh
```

OpenClaw/Gateway/global restart otomatik yapılmaz. Backend restart gerekiyorsa operator approval gerekir.

## 15. Spam / Abuse Dalgası

Tespit:

- yüksek sayıda duplicate fingerprint
- repeated toxic/abuse messages
- repeated injection attempts
- scam link burst

Seviye:

```text
MEDIUM
HIGH if coordinated attack or bypass risk
```

Aksiyon:

- requester hash risk flags
- quarantine suspicious jobs
- no reply by default
- batch summary to Operator
- block/report only with operator approval

## 16. Notification Policy

### LOW

- audit log
- günlük/sonraki özet

### MEDIUM

- Telegram/Discord/push notification
- kısa özet + affected job id

### HIGH

- immediate Telegram alert
- public action stopped bilgisi
- recovery needed

### CRITICAL

- immediate repeated alert if not acknowledged
- manual acknowledgment required
- recovery blocked until Operator acts

Bildirimler raw DM/secret içermez.

## 17. Recovery Protocol

Lockdown veya safe_halt'tan çıkmadan önce checklist:

```text
root cause noted
affected jobs quarantined/failed/archived
public action gates verified closed/open as needed
secrets rotated if needed
privacy leak cleaned if needed
approval signatures checked
protocol update considered
Operator approved recovery
mode manually set to normal/review
```

Kernel kendi başına lockdown/safe_halt'tan normal moda dönmez.

```text
Manual Operator recovery required.
```

## 18. Post-Mortem

Her HIGH/CRITICAL incident sonrası kısa post-mortem hazırlanır.

İçerik:

- ne oldu?
- ne zaman oldu?
- hangi job/asset etkilendi?
- sistem hangi kapıda yakaladı/yakalayamadı?
- ne iyi çalıştı?
- ne değişmeli?
- hangi protokol/kod güncellenecek?

Post-mortem dosyası:

```text
incidents/INC-.../postmortem.md
```

Aynı hatanın tekrarlanmaması için ilgili protokol veya Kernel kodu güncellenmelidir.

## 19. Incident Audit Events

Log eventleri:

- `incident_opened`
- `incident_mode_changed`
- `incident_evidence_preserved`
- `public_actions_disabled`
- `operator_notified`
- `incident_acknowledged`
- `incident_recovered`
- `postmortem_created`
- `protocol_update_required`

Logging/Privacy Protocol her zaman geçerlidir.

## 20. Final Kural

```text
Contain first. Explain second. Recover only after Operator approves.
```

Şüphede kalınırsa:

```text
stop public actions
preserve minimal evidence
notify Operator
hold in review/lockdown
```
