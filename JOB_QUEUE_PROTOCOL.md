# Protocol #1 — Job Queue Protocol (JQP)

JQP, Instagram Studio ajanları arasındaki iletişimi serbest sohbetten çıkarıp kontrollü bir transaction / iş emri sistemine çevirir.

## 1. Amaç

- Ajanların birbirine kontrolsüz metinle emir vermesini engellemek.
- DM/comment gibi untrusted inputları izole etmek.
- Her işi izlenebilir, onaylanabilir ve geri alınabilir hale getirmek.
- Manager, Artist, Executor ve Dispatcher görev sınırlarını netleştirmek.

## 2. Queue Klasör Yapısı

Ana klasör:

```text
/path/to/instagram_studio/queue/
```

Alt klasörler:

```text
pending/         Yeni ve sıraya alınmış işler
processing/      Bir ajan tarafından işlenen işler
needs_approval/  Operator onayı bekleyen işler
failed/          Hata almış veya timeout olmuş işler
completed/       Başarıyla tamamlanan işler
archived/        Eski tamamlanmış işler
raw_inputs/      Ham DM/comment kayıtları; sadece Manager/Dispatcher görür
locks/           Dosya kilidi / çalışma kilidi yardımcıları
```

## 3. Temel Job Object Yapısı

Her iş `.json` dosyasıdır.

Dosya adı önerisi:

```text
ST-YYYYMMDD-HHMMSS-XXXX.json
```

Örnek job:

```json
{
  "schema_version": "jqp.v1",
  "job_id": "ST-20260508-035300-A7K2",
  "priority": "low",
  "type": "IMAGE_GENERATION",
  "status": "pending",
  "agent_flow": ["Manager", "Artist", "Executor"],
  "current_stage": "Manager",
  "stages": {
    "Manager": "pending",
    "Artist": "blocked",
    "Executor": "blocked"
  },
  "metadata": {
    "source": "instagram_dm",
    "source_id": "ig_dm_12345",
    "created_at": "2026-05-08T00:53:00Z",
    "updated_at": "2026-05-08T00:53:00Z",
    "attempts": 0,
    "max_attempts": 3
  },
  "approval": {
    "required": true,
    "status": "pending",
    "approved_by": null,
    "approved_at": null,
    "reason": "post_generation"
  },
  "payload": {
    "raw_input_ref": "raw_inputs/ig_dm_12345.json",
    "brief": {},
    "generation": {},
    "assets": [],
    "text_content": "",
    "publish_target": null
  },
  "risk": {
    "flags": [],
    "notes": ""
  },
  "logs": []
}
```

## 4. Job Type Listesi

Geçerli `type` değerleri:

- `REQUEST_TRIAGE` — DM/comment niyet analizi
- `IMAGE_GENERATION` — görsel üretimi
- `POST_PUBLISH` — post paylaşımı
- `STORY_PUBLISH` — story paylaşımı
- `DM_REPLY` — DM cevabı
- `COMMENT_REPLY` — yorum cevabı
- `COMMENT_MODERATION` — yorum saklama/silme/block review
- `COMMISSION_INQUIRY` — ücretli iş sinyali
- `SYSTEM_CHECK` — sistem/hesap/pipeline kontrolü

Eski/kaçınılacak ad:

- `POST_GENERATION` kullanılmaz; belirsizdir. Görsel üretimi `IMAGE_GENERATION`, paylaşım `POST_PUBLISH` olmalıdır.

## 5. Status Akışı

Temel akış:

```text
pending → processing → completed → archived
```

Onaylı akış:

```text
pending → processing → needs_approval → pending/processing → completed
```

Hatalı akış:

```text
pending/processing → failed
failed → pending   # sadece Dispatcher/Operator retry kararıyla
```

Geçerli `status` değerleri:

- `pending`
- `processing`
- `needs_approval`
- `failed`
- `completed`
- `archived`

## 6. Approval Gate

`requires_human_approval` tek boolean olarak kullanılmaz. Bunun yerine `approval` objesi zorunludur.

```json
"approval": {
  "required": true,
  "status": "pending",
  "approved_by": null,
  "approved_at": null,
  "reason": "commission_signal"
}
```

Geçerli `approval.status` değerleri:

- `not_required`
- `pending`
- `approved`
- `rejected`
- `auto_approved`

Executor yalnızca şu durumlarda public action yapabilir:

```text
approval.required == false && approval.status == "not_required"
```

veya

```text
approval.status == "approved"
```

veya

```text
approval.status == "auto_approved"
```

Executor şu durumda hiçbir şey yapamaz:

- `approval.status == "pending"`
- `approval.status == "rejected"`
- `status == "needs_approval"`
- `risk.flags` içinde yüksek risk bayrağı varsa

## 7. Otomatik Onay Kuralları

Otomatik onay sadece düşük riskli işler için geçerlidir.

Otomatik onaylanabilir:

- basit selam cevabı
- basit teşekkür cevabı
- kullanıcıdan daha net brief isteme
- public olmayan, düşük riskli DM cevabı

Operator onayı gerektirir:

- post/story/reel paylaşımı
- commission sinyali
- fiyat/teslim/ödeme konuşması
- NSFW/spicy sınırına yaklaşan içerik
- takip/block/report gibi hesap aksiyonları
- hesap bio/ayar değişikliği
- tartışmalı, saldırgan veya hukuki riskli içerik

## 8. Role-Based Access Control

### Manager

Yetki:

- Ham DM/comment kayıtlarını okuyabilir.
- Prompt injection filtreler.
- Niyet sınıflandırır.
- `payload.brief` oluşturur.
- `approval` ihtiyacını belirler.
- Artist veya Executor için job hazırlar.

Yasak:

- Instagram’a public action yapmaz.
- Görsel üretmez.
- Executor onayını atlamaz.

### Artist

Yetki:

- Sadece temizlenmiş `payload.brief` görür.
- Prompt/model/LoRA/çözünürlük seçer.
- Görsel üretir.
- `payload.assets` içine dosya yollarını yazar.
- Generation metadata’yı `payload.generation` içine ekler.

Yasak:

- Ham DM/comment metnini okumaz.
- Instagram’a dokunmaz.
- Caption/DM stratejisi üretmez.

### Executor

Yetki:

- Sadece onaylı işleri çalıştırır.
- Hazır `payload.text_content` ve `payload.assets` kullanır.
- Post/story/DM/comment gibi dış aksiyonları uygular.
- Sonuç URL/id bilgisini job’a yazar.

Yasak:

- Ham DM/comment yorumlamaz.
- Kendi başına strateji üretmez.
- Onaysız public action yapmaz.
- `approval.pending` job’a dokunmaz.

### Dispatcher

Dispatcher ajan değil; sistem kernel / trafik polisidir.

Görev:

- Klasörleri izler.
- JSON schema doğrular.
- Job’ları sıradaki aşamaya taşır.
- Atomic move / lock yönetir.
- Timeout ve retry yönetir.
- Hata durumunda Incident Protocol tetikler.

Yasak:

- LLM gibi yorum yapmaz.
- İçerik kararı vermez.
- Approval kararını kendisi üretmez.

## 9. Raw Input İzolasyonu

Ham DM/comment metni job dosyasına doğrudan gömülmez.

Doğru kullanım:

```json
"payload": {
  "raw_input_ref": "raw_inputs/ig_dm_12345.json",
  "brief": {
    "character": "...",
    "scene": "...",
    "style": "..."
  }
}
```

`raw_inputs/` erişimi:

- Manager: okuyabilir
- Dispatcher: taşıma/doğrulama için görebilir
- Artist: okuyamaz
- Executor: okuyamaz

## 10. Lock ve Atomic Move

Aynı job’a iki ajan aynı anda dokunamaz.

Kurallar:

1. Ajan job alırken önce atomic rename ile `pending/` → `processing/` taşır.
2. İşleme başlamadan `locks/<job_id>.lock` oluşturur.
3. İş bitince lock silinir.
4. `updated_at` her state değişiminde güncellenir.
5. Timeout olursa Dispatcher job’ı `failed/` klasörüne taşır.

Lock dosyası örneği:

```json
{
  "job_id": "ST-20260508-035300-A7K2",
  "locked_by": "Artist",
  "locked_at": "2026-05-08T00:54:00Z",
  "expires_at": "2026-05-08T01:24:00Z"
}
```

## 11. Logging Standardı

Her ajan job içindeki `logs` alanına ekleme yapar.

Örnek:

```json
{
  "at": "2026-05-08T00:54:12Z",
  "agent": "Manager",
  "event": "classified_request",
  "message": "DM classified as IMAGE_GENERATION request",
  "safe": true
}
```

Loglarda şunlar tutulmaz:

- şifre
- API key
- private token
- tam ham DM içeriği
- gereksiz kişisel veri

## 12. Risk Flags

Örnek `risk.flags` değerleri:

- `prompt_injection`
- `system_exfiltration_request`
- `approval_bypass_attempt`
- `commission_signal`
- `nsfw_boundary`
- `harassment`
- `spam`
- `copyright_character`
- `minor_or_age_ambiguous`
- `platform_policy_risk`

Yüksek risk flag varsa job otomatik olarak `needs_approval/` klasörüne taşınır.

## 13. Minimal Örnekler

### Basit DM Reply

```json
{
  "schema_version": "jqp.v1",
  "job_id": "ST-20260508-040000-HI01",
  "priority": "low",
  "type": "DM_REPLY",
  "status": "pending",
  "agent_flow": ["Manager", "Executor"],
  "current_stage": "Executor",
  "stages": {
    "Manager": "completed",
    "Executor": "pending"
  },
  "metadata": {
    "source": "instagram_dm",
    "source_id": "ig_dm_hello_1",
    "created_at": "2026-05-08T01:00:00Z",
    "updated_at": "2026-05-08T01:00:00Z",
    "attempts": 0,
    "max_attempts": 3
  },
  "approval": {
    "required": false,
    "status": "auto_approved",
    "approved_by": "ManagerPolicy",
    "approved_at": "2026-05-08T01:00:00Z",
    "reason": "low_risk_greeting"
  },
  "payload": {
    "raw_input_ref": "raw_inputs/ig_dm_hello_1.json",
    "brief": {},
    "generation": {},
    "assets": [],
    "text_content": "Selam, hoş geldin. Request fikrin varsa karakter + sahne + vibe yazabilirsin.",
    "publish_target": "dm:ig_user_123"
  },
  "risk": {
    "flags": [],
    "notes": ""
  },
  "logs": []
}
```

### Görsel Üretim İşi

```json
{
  "schema_version": "jqp.v1",
  "job_id": "ST-20260508-040500-IMG1",
  "priority": "medium",
  "type": "IMAGE_GENERATION",
  "status": "pending",
  "agent_flow": ["Manager", "Artist", "Executor"],
  "current_stage": "Artist",
  "stages": {
    "Manager": "completed",
    "Artist": "pending",
    "Executor": "blocked"
  },
  "metadata": {
    "source": "instagram_dm",
    "source_id": "ig_dm_req_88",
    "created_at": "2026-05-08T01:05:00Z",
    "updated_at": "2026-05-08T01:05:00Z",
    "attempts": 0,
    "max_attempts": 3
  },
  "approval": {
    "required": true,
    "status": "pending",
    "approved_by": null,
    "approved_at": null,
    "reason": "public_post_candidate"
  },
  "payload": {
    "raw_input_ref": "raw_inputs/ig_dm_req_88.json",
    "brief": {
      "character": "elf swordswoman",
      "scene": "snowy mountain shrine",
      "style": "anime illustration",
      "mood": "dramatic, cinematic"
    },
    "generation": {},
    "assets": [],
    "text_content": "",
    "publish_target": null
  },
  "risk": {
    "flags": [],
    "notes": ""
  },
  "logs": []
}
```

## 14. Final Kural

Bir iş public dünyaya temas ediyorsa Executor yalnızca şunu sorar:

> Bu job onaylı mı, asset ve metin hazır mı, target belli mi?

Cevaplardan biri hayırsa job çalıştırılmaz.
