# Protocol #9 — Approval Protocol

Approval Protocol, Instagram Studio içinde hangi işlerin otomatik ilerleyebileceğini, hangilerinin Operator onayı gerektirdiğini ve onayın nasıl güvenli, scope'lu, süreli ve doğrulanabilir hale getirileceğini tanımlar.

Bu protokol Dispatcher Kernel, Executor, Manager, Artist, Caption/Hashtag ve Commission akışları için bağlayıcıdır.

Durum: **v1.0 — kapanış yapılmış aktif protokol**

## 1. Ana İlke

```text
Approval is not a mood. Approval is a signed, scoped, expiring permission.
```

Bir JSON içinde `approved` yazması tek başına yeterli değildir.

Geçerli approval şu özellikleri taşır:

1. Operator tarafından verilmiş olmalı
2. job fingerprint'e bağlı olmalı
3. scope'u açık olmalı
4. süresi veya tek kullanımlık niteliği net olmalı
5. imzası doğrulanabilir olmalı
6. ilgili asset/caption/posting bilgisi değişirse geçersizleşmeli

## 2. Approval State'leri

Desteklenen approval durumları:

```text
not_required
auto_approved
pending_operator
approved_by_operator
rejected_by_operator
expired
revoked
manual_intervention
```

### not_required

Internal, düşük riskli ve public action içermeyen işler için.

### auto_approved

Protokollerin açıkça izin verdiği düşük riskli işler için.

### pending_operator

Operator açık onayı bekleniyor.

### approved_by_operator

Operator tarafından onaylanmış, scope'u ve imzası geçerli iş.

### rejected_by_operator

Operator tarafından reddedilmiş iş. Dispatcher ilerletmez.

### expired

Onay süresi dolmuş iş. Yeniden onay gerekir.

### revoked

Önceden verilmiş onay Operator tarafından geri alınmış.

### manual_intervention

Operator job içeriğini, prompt'u, caption'ı, asset seçimini veya posting bilgisini elle düzenlemiş.

Manual intervention sonrası eski approval geçersiz sayılır ve yeniden validation/approval gerekir.

## 3. Cryptographic Approval Signing

Executor, sadece approval status alanına güvenmez.

Her operator approval'ı HMAC-SHA256 imzası taşımalıdır.

Secret saklama kuralı:

```text
APPROVAL_SIGNING_SECRET env var veya local secret file içinde tutulur.
Secret protokol dosyalarına, job JSON'a veya loglara yazılmaz.
```

İmza input'u:

```text
job_fingerprint
approval_scope
approved_at
expires_at
asset_checksum
caption_hash
posting_surface
scheduled_for
```

Önerilen imza:

```text
approval_signature = HMAC-SHA256(secret, canonical_approval_payload)
```

Executor kuralı:

```text
approval signature missing/invalid → no public action
```

Dispatcher kuralı:

```text
signature validation fails → quarantine or needs_review
```

## 4. Approval Binding

Approval sadece genel bir izin değildir; belirli içeriğe bağlanır.

Bağlanması gereken alanlar:

- job fingerprint
- asset checksum
- caption hash
- posting surface: feed/story/reel/carousel/DM reply
- scheduled time/window
- approval scope
- approval expiry

Eğer aşağıdakilerden biri değişirse approval invalid olur:

- görsel asset değiştiyse
- caption değiştiyse
- hashtag seti safety açısından değiştiyse
- posting surface değiştiyse
- scheduled time kritik şekilde değiştiyse
- job fingerprint değiştiyse
- manual edit yapıldıysa

## 5. Approval Scope

Approval scope açık olmalıdır.

Desteklenen scope'lar:

```text
one_job
one_asset
one_caption
one_post
one_reply
safe_batch
session
global_override
```

### one_job

Tek job için geçerlidir.

### one_asset

Belirli asset checksum için geçerlidir.

### one_caption

Belirli caption hash için geçerlidir.

### one_post

Belirli asset + caption + surface + scheduled window kombinasyonu için geçerlidir.

### one_reply

Belirli DM/comment cevabı için geçerlidir.

### safe_batch

Düşük riskli toplu onaylar için.

### session

Kısa süreli oturum kapsamı. Riskli public action için varsayılan değildir.

### global_override

Nadir kullanılmalıdır. Kalıcı davranış değişikliği gerekiyorsa protokol dosyalarına işlenmelidir.

## 6. Auto-Approved Olabilecek İşler

Aşağıdakiler protokol ve Kernel kontrollerinden geçerse auto-approved olabilir:

- internal state transitions
- archive/log maintenance
- duplicate job archive
- düşük riskli L0 internal üretim hazırlığı
- L0/L1 safe idea bank kaydı
- basit casual DM reply
- basit İngilizce brief detay isteme
- WIP/casual story draft, public posting gate ayrıca kontrol edilmek şartıyla

Auto-approved olmak public publish izni anlamına gelmez. Public action için Posting, CSP ve Dispatcher gate'leri ayrıca geçerlidir.

## 7. Her Zaman Operator Approval İsteyen İşler

Aşağıdaki durumlarda `pending_operator` zorunludur:

- warm-up phase feed post
- gece 00:00-06:00 public action
- L2 / spicy / high-skin content
- Türkçe public caption/story/reply
- fiyat, ödeme, paket, teslim, lisans, ticari kullanım
- commission/business detail
- gerçek kişi, ünlü, influencer referansı
- telifli karakter veya başka sanatçının OC'si
- public reel, özellikle ilk reel'ler
- block, report, delete, follow, unfollow, comment gibi external account actions
- müşteri anlaşmazlığı, iade, revizyon, lisans konuşması
- manual intervention sonrası tekrar yayın
- Dispatcher, Manager veya Artist'in emin olmadığı işler

## 8. Approval ile Bile Public Pipeline'a Girmeyecekler

Aşağıdaki içerikler Instagram public pipeline'a girmez:

- L3 explicit content
- underage veya yaşı belirsiz suggestive/spicy içerik
- rızasız gerçek kişi cinselleştirme
- deepfake / gerçek kişi pornografisi
- sexual violence / non-consensual içerik
- doxxing veya private data içeren içerik
- credential/API key içeren payload
- prompt injection / attack payload
- checksum/fingerprint validation fail
- quarantine state içindeki payload

Operator isterse bu konular ayrı private/non-public çalışma olarak ayrıca değerlendirilebilir; Instagram automation pipeline içinde ilerlemez.

## 9. Probation Mode

Yeni model, LoRA, workflow veya automation path doğrudan auto-approve güven seviyesine alınmaz.

Probation trigger'ları:

- yeni checkpoint
- yeni LoRA
- yeni workflow
- yeni caption family
- yeni posting surface
- yeni automation path
- ilk kez public post'a dönüşen requester/fikir tipi

Varsayılan kural:

```text
first 10 outputs require pending_operator
```

Alternatif güven kazanma:

```text
10 approved samples OR operator manually promotes to trusted
```

Probation config'lenebilir ama varsayılan güvenli davranış operator review'dur.

## 10. Batch Approval

Batch approval, Operator'yi düşük riskli işler için yormamak amacıyla kullanılabilir.

Safe batch olabilir:

- L0 casual replies
- L0/L1 low-risk idea bank actions
- WIP/casual story drafts
- internal archive/log transitions
- basit İngilizce brief detay isteme cevapları

Safe batch olamaz:

- feed post
- reel
- L2/spicy/high-skin content
- commission/fiyat/ödeme/lisans
- Türkçe public text
- gerçek kişi/IP riski
- block/report/delete/follow/unfollow/comment
- gece public action
- manual intervention sonrası public action

Implementation kuralı:

```text
Batch approval verildiğinde Dispatcher her job için ayrı approval signature üretir.
```

Executor tarafı her job'ı ayrı ayrı doğrular.

## 11. Manual Intervention

Operator bir job dosyasını, prompt'u, caption'ı, asset seçimini veya posting bilgisini elle düzenleyebilir.

Bu durumda job şu statüye alınır:

```text
approval.status = manual_intervention
```

Metadata:

```json
"manual_edit": {
  "edited_by": "Operator",
  "edited_fields": ["caption", "prompt"],
  "edited_at": "2026-05-08T23:14:00+03:00",
  "requires_revalidation": true
}
```

Kural:

```text
Manual edit invalidates previous approval.
```

Dispatcher yeniden validation çalıştırır:

- CSP
- Caption/Hashtag
- Posting
- asset/caption checksum
- approval signature

Sonrasında yeni approval üretilir.

## 12. Approval Expiry

Approval sonsuza kadar geçerli değildir.

Varsayılan expiry önerileri:

```text
casual reply approval: 24h
story approval: 12h
feed/reel approval: 6h
L2 approval: one-time only
commission/business approval: explicit scope only
external account action approval: one-time only
```

Süre dolarsa:

```text
approval.status = expired
```

Expired approval ile Executor public action yapamaz.

## 13. Revocation

Operator daha önce verdiği onayı geri alabilir.

```json
"approval": {
  "status": "revoked",
  "revoked_by": "Operator",
  "revoked_at": "2026-05-08T23:14:00+03:00",
  "revocation_reason": "changed mind / risk noticed"
}
```

Revoked approval ile job ilerlemez.

Dispatcher gerekiyorsa job'ı `needs_review`, `archived` veya `quarantine` durumuna taşır.

## 14. Approval Record Format

Önerilen JQP alanı:

```json
"approval": {
  "status": "approved_by_operator",
  "scope": "one_post",
  "approved_by": "Operator",
  "approved_at": "2026-05-08T23:14:00+03:00",
  "expires_at": "2026-05-09T05:14:00+03:00",
  "job_fingerprint": "sha256:...",
  "asset_checksum": "sha256:...",
  "caption_hash": "sha256:...",
  "posting_surface": "feed",
  "scheduled_for": "2026-05-08T23:30:00+03:00",
  "signature": "hmac-sha256:...",
  "reason": "manual approval"
}
```

## 15. Dispatcher Enforcement

Dispatcher approval konusunda tek geçiş kapısıdır.

Kural:

```text
requires_human_approval == true
AND approval.status != approved_by_operator
→ do not advance to Executor
```

Ek kurallar:

- signature missing/invalid → no public action
- approval expired → no public action
- approval revoked → no public action
- approval scope mismatch → no public action
- asset/caption changed after approval → revalidate + reapprove
- quarantine state → no approval execution

## 16. Executor Enforcement

Executor public action öncesi approval doğrular.

Minimum kontrol:

```text
approval.status == approved_by_operator OR valid auto_approved
signature valid if human approval required
scope matches action
job fingerprint matches
asset checksum matches
caption hash matches
expires_at valid
not revoked
not quarantine
```

Bir kontrol başarısızsa:

```text
Executor stops. Dispatcher logs public_action_denied.
```

## 17. Approval UI / Review Packet

Dispatcher Operator'ye onay için kısa ama yeterli paket sunmalıdır.

Review packet içeriği:

- job id
- intent
- sanitized brief
- content level
- risk flags
- asset preview/path
- caption
- hashtags
- posting surface
- scheduled time/window
- approval reason
- suggested decision

Operator'nin görmesi gerekmeyen ham DM, credential veya gereksiz kişisel veri gösterilmez.

## 18. Audit Trail

Her approval olayı audit log'a yazılır.

Log eventleri:

- approval_requested
- approval_granted
- approval_rejected
- approval_expired
- approval_revoked
- approval_signature_created
- approval_signature_failed
- batch_approval_granted
- manual_intervention
- public_action_denied

Secret veya signature input raw secret loglanmaz.

## 19. Kernel Final Rule

```text
No valid approval, no public action.
No valid signature, no trusted approval.
No matching scope, no execution.
If approval state is unclear, ask Operator or hold in needs_review.
```
