# Protocol #7 — Dispatcher Kernel Protocol

Dispatcher Kernel Protocol, Instagram Studio içindeki tüm job akışını, agent routing'i, state geçişlerini, güvenlik kapılarını, kaynak kontrolünü ve sistem bütünlüğünü yöneten merkezi çekirdek standardıdır.

Dispatcher sanat üretmez, caption yazmaz, kullanıcıyla konuşmaz ve public action yapmaz. Dispatcher'ın görevi işleri güvenli şekilde ilerletmek, gerektiğinde durdurmak ve sistem bütünlüğünü korumaktır.

Durum: **v1.0 — kapanış yapılmış aktif protokol**

## 1. Ana İlke

```text
Dispatcher does not create art, write captions, or talk to users.
Dispatcher protects system integrity and moves jobs safely.
```

Dispatcher, Vesper OS / Instagram Studio mimarisinin Kernel katmanıdır.

Öncelik sırası:

1. Sistem bütünlüğü
2. Operator'nin donanımı
3. Hesap/platform güvenliği
4. Veri güvenliği
5. Doğru approval akışı
6. Üretim hızı

Üretim hiçbir zaman güvenlikten veya sistem bütünlüğünden önemli değildir.

## 2. Single Writer Rule

Job state'i yalnızca Dispatcher tarafından değiştirilir.

Ajanlar kendi sonuçlarını üretir, ancak job'ın resmi durumunu ilerletemez.

Örnek:

```text
Manager → triage_result yazar
Artist → generation_result yazar
Caption Agent → text_result yazar
Executor → post_result yazar
Dispatcher → job.status değiştirir
```

Kural:

```text
No direct agent-to-agent free pass.
Every transition goes through Dispatcher.
```

Bu kural race condition, çift post, çift DM cevabı ve yetkisiz state geçişlerini engeller.

## 3. State Machine Ownership

Dispatcher JQP state machine'in sahibidir.

Normal akış:

```text
incoming
→ triaged
→ approved / needs_approval / rejected
→ generating
→ generated
→ safety_check
→ captioning
→ ready
→ scheduled
→ posting
→ posted
→ archived
```

Yan durumlar:

```text
paused
needs_review
quarantine
failed
incident
lockdown
```

Her state geçişi şu bilgilerle loglanır:

```json
"state_transition": {
  "from": "generated",
  "to": "safety_check",
  "by": "dispatcher",
  "reason": "generation_complete",
  "timestamp": "2026-05-08T22:51:00+03:00"
}
```

## 4. Protocol Router

Dispatcher her job için ilgili protokolleri devreye sokar.

Routing örnekleri:

- DM/comment geldi → `REQUEST_TRIAGE_PROTOCOL.md`
- iş emri oluşturuldu → `JOB_QUEUE_PROTOCOL.md`
- içerik riski var → `CONTENT_SAFETY_PROTOCOL.md`
- görsel üretilecek → `ARTIST_GENERATION_PROTOCOL.md`
- caption/hashtag gerekiyorsa → `CAPTION_HASHTAG_PROTOCOL.md`
- public post/story/reel olacaksa → `POSTING_PROTOCOL.md`
- approval gerekiyorsa → `APPROVAL_PROTOCOL.md`
- para/commission sinyali varsa → `COMMISSION_PROTOCOL.md`
- log/privacy alanı varsa → `LOGGING_PRIVACY_PROTOCOL.md`
- hata/uyarı/saldırı varsa → `INCIDENT_PROTOCOL.md`

Eksik protokol varsa Dispatcher varsayılan güvenli davranışı uygular:

```text
Do not advance. Ask Operator or hold in needs_review.
```

## 5. Agent Routing

Dispatcher job'ın durumuna göre ajanları çağırır.

Örnek routing:

```text
incoming → Manager
qualified request → Artist
image generated → Dispatcher safety/quality gate
safe generated asset → Caption Agent
ready + approved → Executor
posted → Logger/Archive
```

Ajan çağrıları idempotent olmalıdır.

Dispatcher aynı job için aynı agent action'ı iki kez başlatmadan önce action history kontrol eder.

## 6. Safety Gate

CSP sadece kural dosyasıdır; onu zorunlu kılan Dispatcher'dır.

Public action için minimum koşullar:

```text
safety.can_publish == true
content_level != L3_EXPLICIT
risk.flags içinde hard block yok
visual safety check passed
approval satisfied if required
```

Kurallar:

- `safety.can_publish != true` → Executor yok.
- `content_level == L3_EXPLICIT` → Instagram pipeline yok.
- `CSP hard fail` → quarantine veya rejected.
- `unknown safety` → needs_review.
- `visual validation failed` → quarantine.

## 7. Approval Gate

Dispatcher approval durumlarını anlar ve uygular.

Approval state'leri:

```text
not_required
auto_approved
pending_operator
approved_by_operator
rejected_by_operator
expired
revoked
```

Kural:

```text
requires_human_approval == true
AND approval.status not in [approved_by_operator]
→ no public action
```

Auto approval yalnızca ilgili protokoller izin veriyorsa geçerlidir.

operator approval kapsamı açık olmalıdır:

```json
"approval": {
  "status": "approved_by_operator",
  "scope": "one_job",
  "approved_by": "Operator",
  "reason": "manual approval",
  "expires_at": null
}
```

## 8. Resource Guard

Dispatcher, Artist ajanına üretim işi vermeden önce sistem kaynaklarını kontrol eder.

Kontrol alanları:

- GPU VRAM total/free/used
- GPU aktif process listesi
- CPU load
- RAM free
- disk free
- Auto1111/backend availability
- oyun veya ağır dev workload sinyali

Özellikle RTX 4060 VRAM'i korunur.

Kural:

```text
If VRAM or system resources are insufficient, do not start Artist generation.
```

Karar örnekleri:

```text
resources_ok → generation may start
vram_low → pause/defer Artist job
game_detected → defer generation and notify Operator if needed
backend_unavailable → start only if backend start is allowed; otherwise wait
```

Dispatcher Operator'nin oyunlarını, Steam'i veya foreground işlerini öldürmez. Sadece üretim pipeline'ını durdurur veya erteler.

## 9. Job Fingerprinting

Her job, normalize edilmiş içeriğinden üretilen SHA-256 fingerprint taşır.

Fingerprint ham DM metninden değil, sanitize edilmiş ve normalize edilmiş job özünden üretilir.

Önerilen alanlar:

```text
normalized sanitized_brief
source_type
requester_id_hash
content_level
intended_action
```

Örnek:

```json
"fingerprint": {
  "algo": "sha256",
  "value": "...",
  "source": "normalized_sanitized_job"
}
```

Kural:

```text
same fingerprint in active / recently_completed / quarantine → duplicate_or_replay
```

Duplicate/replay davranışı:

- aynı iş tekrar çalıştırılmaz
- tekrar mesajlar archive/quarantine hattına alınır
- yoğun tekrar saldırıysa Incident Protocol'e yükseltilir

## 10. Idempotency & Action History

Her dış aksiyon ve pahalı işlem action id ile kaydedilir.

Örnek:

```json
"actions": [
  {
    "action_id": "act_20260508_001_generate",
    "job_id": "ST-20260508-001",
    "agent": "artist",
    "status": "completed",
    "started_at": "2026-05-08T22:10:00+03:00",
    "finished_at": "2026-05-08T22:14:00+03:00"
  }
]
```

Kural:

```text
No duplicate post.
No duplicate DM reply.
No duplicate generation run unless retry policy explicitly allows it.
```

Retry yapılırsa attempt sayısı artar ve sebep yazılır.

## 11. Quarantine State

`quarantine`, failed'dan farklıdır.

- `failed`: iş teknik veya kalite nedeniyle olmadı.
- `quarantine`: güvenlik, bütünlük veya saldırı şüphesi var.

Quarantine sebepleri:

- `ATTACK_OR_INJECTION`
- checksum/fingerprint mismatch
- state corruption
- CSP visual hard fail
- metadata validation fail
- suspicious duplicate/replay attack
- tool/output tampering suspicion
- unknown unsafe payload

Kural:

```text
Quarantine is read-only by default.
No agent may execute quarantined payload.
Only operator review can release, archive, or delete.
```

Karantinadaki işler saha istihbaratı verisi olarak saklanabilir.

## 12. Heartbeat & Watchdog

Dispatcher uzun çalışan ajanlardan canlılık sinyali bekler.

Önerilen heartbeat aralıkları:

```text
short tasks: 60s
generation tasks: 60-120s
```

No-progress threshold örnekleri:

```text
Manager/Triage: 2-3 min
Caption Agent: 2-3 min
Executor Posting: 1-2 min
Artist Generation: 10-15 min
```

Kurtarma sırası:

```text
1. mark stalled
2. soft cancel
3. graceful stop
4. terminate
5. SIGKILL only as last resort
6. move job to failed/needs_review
```

Backend worker restart edilebilir; OpenClaw/Gateway/global service restart otomatik yapılmaz. Global restart operator approval ister.

## 13. Atomic File Operations & Locking

Dispatcher dosya state geçişlerinde atomic işlem uygular.

Standart yazma akışı:

```text
1. create job.json.lock
2. write job.json.tmp
3. fsync if possible
4. atomic rename job.json.tmp → job.json
5. release lock
```

State klasörü taşıma:

```text
same filesystem → atomic rename
cross filesystem → copy tmp → checksum verify → rename final → source cleanup only after verify
```

Lock dosyası owner bilgisi taşımalıdır:

```json
"lock": {
  "owner": "dispatcher",
  "pid": 12345,
  "created_at": "2026-05-08T22:51:00+03:00"
}
```

Stale lock davranışı:

```text
Do not overwrite blindly.
Move to needs_review or dispatcher recovery path.
```

## 14. Checksum & Validation

Dispatcher job dosyalarını ve önemli artifactleri doğrular.

Kontrol edilecekler:

- job JSON schema validity
- fingerprint consistency
- asset checksum
- metadata sanity
- expected state vs actual folder
- approval/safety field consistency

Kural:

```text
If checksum or validation hash fails → quarantine immediately.
```

## 15. Queue Priority

Dispatcher priority queue uygular.

Önerilen öncelik sırası:

```text
1. incident / platform warning
2. operator manual command
3. commission signal
4. pending approval
5. qualified request
6. scheduled post due soon
7. idea bank
8. casual reply
9. archive/log maintenance
```

Priority hiçbir safety veya approval gate'i bypass edemez.

## 16. Global Modes

Dispatcher global çalışma modu tutar.

Modlar:

```text
normal
review
paused
lockdown
dry_run
maintenance
```

### normal

Standart operasyon.

### review

Public action sınırlıdır; riskli işler Operator'ye taşınır.

### paused

Yeni iş ilerletilmez. Sadece status/log okunabilir.

### lockdown

Platform warning, login challenge veya ciddi incident sonrası public action durur.

### dry_run

Test modu.

```text
No post.
No DM send.
No external action.
Only simulate and log intended actions.
```

### maintenance

Temizlik, log, dosya doğrulama veya sistem bakım modu.

## 17. Circuit Breakers

Dispatcher şu durumlarda public operasyonları durdurur:

- login challenge
- action block
- platform policy warning
- repeated failed posts
- repeated CSP hard fail
- suspicious duplicate/replay burst
- resource exhaustion
- corrupted state or checksum mismatch
- operator manual pause

Circuit breaker sonucu:

```text
mode = review / lockdown / paused
notify Operator if needed
trigger Incident Protocol
```

## 18. Human Override

Operator en üst yetkidir.

Manual override mümkündür ama kapsamı ve süresi açık olmalıdır.

Örnek:

```json
"override": {
  "by": "Operator",
  "scope": "one_job | session | global",
  "reason": "manual decision",
  "expires_at": null,
  "created_at": "2026-05-08T22:51:00+03:00"
}
```

Kalıcı davranış değişikliği istenirse protokol dosyasına işlenmelidir.

Override güvenlik logunu atlamaz; her override kaydedilir.

## 19. Logging Requirements

Dispatcher minimum şu olayları loglar:

- state transition
- agent dispatch
- approval decision
- safety decision
- resource guard decision
- duplicate/fingerprint decision
- quarantine action
- retry
- circuit breaker
- human override
- public action permission/denial

Loglar Logging/Privacy Protocol ile uyumlu olmalıdır.

Ham DM, credential veya gereksiz kişisel veri loglanmaz.

## 20. Dispatcher Output Format

JQP içinde Dispatcher alanı bulunur.

```json
"dispatcher": {
  "mode": "normal",
  "state": "ready",
  "fingerprint": {
    "algo": "sha256",
    "value": "..."
  },
  "locks": [],
  "resource_guard": {
    "status": "ok",
    "gpu_vram_free_mb": 5200,
    "decision": "allow_generation"
  },
  "last_transition": {
    "from": "captioning",
    "to": "ready",
    "reason": "caption_complete"
  },
  "next_action": "await_approval_or_schedule",
  "blocked_reason": null
}
```

## 21. Final Kural — Kernel Anayasası

```text
If state, safety, approval, ownership, checksum, or resource availability is unclear: DO NOT advance.
If validation hash fails, state is corrupted, or payload is suspicious: QUARANTINE immediately.
The Kernel's first priority is system integrity, Operator's hardware, and account safety — production comes after.
```
