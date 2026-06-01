# Protocol #8 — Kernel Implementation Plan

Kernel Implementation Plan, `DISPATCHER_KERNEL_PROTOCOL.md` içindeki Vesper OS / Dispatcher Kernel kurallarının Python tarafında nasıl modüllere ayrılacağını ve MVP olarak nasıl ayağa kaldırılacağını tanımlar.

Bu dosya policy değil, implementation roadmap'tir. Kernel'in anayasal kuralları için `DISPATCHER_KERNEL_PROTOCOL.md` esas alınır.

Durum: **v0.1 — MVP iskeleti oluşturuldu**

## 1. Ana İlke

```text
Markdown protocols define the law.
Python Kernel enforces the law.
Queue JSON files are the filesystem database.
Agents are workers, not state owners.
```

Python Kernel'in ilk hedefi tam otomasyon değil; güvenli state geçişi, dosya bütünlüğü, kaynak farkındalığı ve audit trail sağlamaktır.

## 2. Hedef Dosya Yapısı

```text
instagram_studio/
  agent_loop.py
  setup.py

  dispatcher/
    __init__.py
    config.py
    kernel.py
    state_machine.py
    router.py
    resource_guard.py
    locks.py
    validators.py
    fingerprint.py
    approval.py
    logger.py
    watchdog.py

  executor/
    __init__.py
    interface.py
    instagram_private.py
    browser_fallback.py
    graph_api.py
    export_package.py

  queue/
    incoming/
    pending/
    processing/
    generated/
    safety_check/
    captioning/
    ready/
    scheduled/
    posting/
    posted/
    needs_approval/
    needs_review/
    quarantine/
    failed/
    archived/

  logs/
    audit/
    runtime/
```

## 3. Module Responsibilities

### `setup.py`

Bootstrapping script.

Görevleri:

- queue klasörlerini oluşturur
- log klasörlerini oluşturur
- dispatcher package iskeletini doğrular
- smoke test için örnek config/path kontrolü yapar

### `agent_loop.py`

Ana heartbeat loop.

Görevleri:

- belirli aralıklarla Dispatcher tick çalıştırır
- ileride watchdog tabanlı event loop'a evrilebilir
- şimdilik filesystem polling yapabilir

### `dispatcher/config.py`

Merkezi path ve threshold ayarları.

İçerir:

- `BASE_DIR`
- `QUEUE_DIR`
- `LOG_DIR`
- queue state listesi
- Resource Guard thresholdları
- watchdog timeoutları

### `dispatcher/kernel.py`

Dispatcher'ın merkezi karar motoru.

Görevleri:

- next job seçer
- lock alır
- validate eder
- fingerprint kontrol eder
- Resource Guard çalıştırır
- state transition uygular
- route kararını verir
- audit event yazar

Kernel sanat üretmez, caption yazmaz, DM göndermez ve public post atmaz.

### `dispatcher/state_machine.py`

Geçerli state transition kuralları.

Örnek:

```text
incoming → pending
pending → processing
processing → generated / needs_review / failed / quarantine
generated → safety_check
ready → scheduled / posting / needs_approval
```

Geçersiz geçişler quarantine veya needs_review sinyali üretir.

### `dispatcher/router.py`

State + payload + protocol sonuçlarına göre next action seçer.

Örnek actionlar:

```text
run_manager_triage
run_artist_generation
run_safety_check
run_caption_agent
await_approval
run_executor_post
archive_job
```

MVP'de actionlar placeholder olabilir; state güvenliği önceliklidir.

### `dispatcher/resource_guard.py`

Donanım koruyucu.

Görevleri:

- `nvidia-smi` ile VRAM kullanımını okur
- `psutil` varsa CPU/RAM yükünü okur
- oyun/ağır workload processlerini koklar
- `OK`, `THROTTLED`, `BLOCKED`, `UNKNOWN` kararı üretir

Kritik kural:

```text
Operator oyun oynuyorsa veya VRAM düşükse Artist generation başlamaz.
```

Örnek ağır process sinyalleri:

```text
TheBazaar.exe
Sekiro
EldenRing
eldenring.exe
renpy
code
godot
unity
```

### `dispatcher/locks.py`

OS-level locking ve atomic write/move.

Görevleri:

- `.lock` dosyası oluşturur
- Linux `fcntl.flock()` ile exclusive lock alır
- `.tmp` dosyaya yazar
- aynı filesystem içinde atomic rename uygular
- cross-filesystem move için checksum verify yolu sağlar

### `dispatcher/validators.py`

Schema, security ve consistency validation.

Görevleri:

- job JSON temel alanlarını kontrol eder
- injection/security suspect pattern arar
- approval/safety tutarsızlıklarını yakalar
- validation sonucu döndürür

MVP'de dependency azaltmak için stdlib validation kullanılabilir. İleride `jsonschema` veya `pydantic` eklenebilir.

### `dispatcher/approval.py`

Approval signing ve verification modülü.

Görevleri:

- `APPROVAL_SIGNING_SECRET` env var veya local secret file üzerinden HMAC secret yükler
- secret yoksa güvenli local secret üretir
- approval payload'ını canonical hale getirir
- HMAC-SHA256 signature üretir
- approval signature doğrular
- expiry, fingerprint ve status kontrolleri yapar

Secret path:

```text
~/.config/instagram-studio/secrets/instagram_studio_approval_signing_secret
```

Not:

```text
Secret project/media mount içinde tutulmaz; chmod desteklenmeyen mountlarda permission zayıflığı olabilir.
```

### `dispatcher/fingerprint.py`

Job imzası üretir.

Kural:

- timestamp, job_id, attempt_count gibi değişken alanlar hash'e girmez
- sanitize edilmiş öz alanlar normalize edilir
- SHA-256 üretilir

Hash input adayları:

```text
sanitized_brief
source_type
requester_id_hash
content_level
intended_action
```

### `executor/`

External action layer governed by `EXECUTOR_PROTOCOL.md`.

Görevleri:

- DM inbox okuma ve DM reply akışlarını adapter arkasına almak
- public post/story/reel publish işlemlerini Kernel/Approval/Posting guardrail'lerine bağlamak
- primary autonomous Instagram adapter'ı risk-gated çalıştırmak
- browser fallback'i sadece explicit risk/failover durumlarında kullanmak
- Graph API'yi optional düşük-risk kanal olarak desteklemek
- manual export package'ı product path değil safe-mode olarak tutmak
- challenge/warning/rate-limit durumlarında fail-closed + incident escalation yapmak

Kritik ürün kararı:

```text
The studio vision is autonomy. Manual export is safe-mode, not the default architecture.
```

### `dispatcher/logger.py`

Audit trail.

Debug log değil, denetim izi üretir.

Event tipleri:

```text
state_transition
agent_dispatch
resource_guard
validation
fingerprint
duplicate_detected
quarantine
retry
approval
incident
manual_override
public_action_denied
```

### `dispatcher/watchdog.py`

Uzun süren/stuck işleri tespit eder.

MVP'de timeout kontrolü sağlar; ileride gerçek heartbeat eventleriyle genişletilir.

## 4. MVP Boot Sequence

### Step 1 — Filesystem Database

`setup.py` çalışır:

```text
queue/* klasörleri oluşturulur
logs/audit ve logs/runtime oluşturulur
dispatcher package doğrulanır
```

### Step 2 — Safe Move

`locks.py + state_machine.py` ile temel hareket:

```text
incoming/job.json
→ lock acquire
→ validate
→ fingerprint
→ pending/job.json
→ audit log
```

### Step 3 — Heartbeat Loop

`agent_loop.py`:

```text
while true:
  Dispatcher.tick()
  sleep(interval)
```

### Step 4 — Resource-Aware Dispatch

Artist generation route edilmeden önce:

```text
resource_guard.check()
OK → allow
THROTTLED → defer
BLOCKED → pause job
UNKNOWN → needs_review or conservative defer
```

## 5. MVP Safety Boundaries

MVP Kernel şunları yapabilir:

- queue klasörü kurmak
- job JSON okumak/yazmak
- state transition yapmak
- lock almak
- audit log yazmak
- duplicate/fingerprint kontrol etmek
- approval HMAC signature üretmek/doğrulamak
- resource guard kararı vermek
- quarantine'a taşımak

MVP Kernel şunları yapmaz:

- Instagram'a post atmaz
- DM göndermez
- Auto1111'i otomatik zorla başlatmaz
- Operator'nin oyunlarını kapatmaz
- OpenClaw/Gateway restart yapmaz
- approval bypass yapmaz

## 6. First Useful Tick

İlk çalışan sürüm için hedef:

```text
incoming klasöründeki valid job → pending'e güvenli taşınır.
attack/suspicious job → quarantine'a taşınır.
duplicate job → archived veya quarantine'a alınır.
her şey audit log'a yazılır.
```

Bu başarıldığında Kernel'in kalbi atmaya başlamış sayılır.

## 7. Final Rule

```text
Start small, but enforce the Kernel laws from day one.
A weak MVP is acceptable; unsafe state mutation is not.
```
