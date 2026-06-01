# Protocol #6 — Artist Generation Protocol

Artist Generation Protocol, `sanitized_brief` objesinin güvenli, kaliteli, tekrar üretilebilir ve Instagram'a uygun görsel çıktıya dönüştürülme standardını belirler.

Bu protokol Artist ajanı için bağlayıcıdır. Manager, CSP, JQP, Posting, Caption/Hashtag ve Approval protokolleriyle birlikte çalışır.

Durum: **v1.0 — kapanış yapılmış aktif protokol**

## 1. Ana İlke

Artist'in görevi sadece güzel görsel üretmek değildir.

Artist aynı anda şunları korur:

1. Karakter kimliği
2. Görsel kalite
3. CSP güvenliği
4. Instagram crop/publish uygunluğu
5. Tekrar üretilebilirlik
6. VRAM ve backend istikrarı

```text
Beautiful is not enough. Safe, consistent, publishable, and reproducible.
```

## 2. Input Standardı

Artist ham DM ile çalışmaz.

Artist yalnızca Manager tarafından üretilmiş `sanitized_brief` veya JQP payload'ı ile çalışır.

Minimum input:

```json
"sanitized_brief": {
  "character": "Vesper",
  "core_identity": "teal hair, red eyes, adult fictional character",
  "dynamic_context": "rainy neon alley, black leather outfit, confident pose",
  "mood": "cinematic, gritty, stylish",
  "safety": {
    "content_level": "L1_SUGGESTIVE",
    "can_generate": true,
    "can_publish": true
  }
}
```

Ham DM, kullanıcı özel bilgisi veya injection içeren metin prompt'a taşınmaz.

## 3. Brief → Prompt Dönüşümü

Artist prompt'u üç ana bloğa böler.

### A. Core Identity

Karakterin değişmez fiziksel ve stil kimliği.

Vesper gibi ana karakterlerde bu blok prompt'un başına yazılır.

Örnek:

```text
Vesper, adult fictional woman, teal hair, red eyes, sharp gaze, confident expression
```

Core identity korunması gereken alandır. Göz rengi, saç rengi, temel yüz ifadesi veya karakter silueti ciddi saparsa görsel winner olamaz.

### B. Dynamic Context

Brief'e özel aksiyon, ortam, kıyafet, kamera ve ışık detayları.

Örnek:

```text
rainy neon alley, black leather jacket, cinematic low light, wet pavement reflections, standing pose
```

### C. Quality / Style Tags

Model ailesine göre kalite ve stil tagleri eklenebilir.

Örnek:

```text
high quality, detailed illustration, cinematic lighting, gritty texture, sharp focus
```

`masterpiece`, `best quality`, `highres` gibi tagler gerektiğinde kullanılabilir ancak körlemesine prompt şişirme yapılmaz. Aktif model ailesi hangi taglerden iyi sonuç alıyorsa o profil tercih edilir.

## 4. Default Checkpoint

Varsayılan checkpoint:

```text
waiIllustriousSDXL_v160
```

Dosya:

```text
waiIllustriousSDXL_v160.safetensors
```

Bu checkpoint Instagram Studio'nun default anime/stylized character üretim modelidir.

Gerekirse ileride Operator kararıyla değiştirilebilir.

## 5. Model & LoRA Stratejisi

### Base Model

Default:

```text
waiIllustriousSDXL_v160
```

Alternatif model seçimi yalnızca şu durumlarda değerlendirilir:

- brief farklı bir gerçekçilik/stil gerektiriyorsa
- default model hedefi tutturamıyorsa
- Operator özel olarak başka checkpoint isterse
- backend/model catalog güncellenmişse

### Character LoRA

Karakter tutarlılığı için karakter LoRA'sı mevcutsa kullanılabilir.

Önerilen aralık:

```text
character_lora_weight: 0.6 - 0.8
```

Karakter LoRA'sı kimliği bozuyorsa ağırlık düşürülür veya operator review'a alınır.

### Outfit / Mood LoRA

Outfit ve mood LoRA kullanımı opsiyoneldir.

Kural:

```text
If matching outfit/mood LoRA exists in local catalog, Artist may use it.
If not, render the outfit/mood through normal prompt engineering.
```

Artist olmayan LoRA'yı varsaymaz, uydurmaz veya zorunlu saymaz.

Önerilen aralık:

```text
outfit_or_mood_lora_weight: 0.3 - 0.7
```

Toplam LoRA yükü karakter kimliği, anatomi veya kaliteyi bozuyorsa azaltılır.

LoRA sistemi ileride ayrıca customize edilebilir; v1.0 için temel yaklaşım sade tutulur.

## 6. Teknik Presetler

### Feed Portrait

Instagram 4:5 için default üretim hedefi:

```text
864x1080
```

Backend ve VRAM uygunsa alternatif:

```text
1024x1280
```

### Story / Reel

Story veya reel için hedef oran 9:16'dır.

Önerilen üretim presetleri:

```text
768x1344
veya
1080x1920 if stable/VRAM allows
```

### Square Fallback

```text
1024x1024
```

Square fallback yalnızca brief veya post planı kare görsel gerektiriyorsa kullanılır.

## 7. Sampling Standardı

Default sampler seçenekleri:

```text
DPM++ 2M Karras
Euler a
```

Default step aralığı:

```text
25 - 30 steps
```

CFG, sampler ve step değerleri aktif checkpoint profilinde daha iyi sonuç veren değerlere göre optimize edilebilir.

Amaç:

```text
quality first, but no wasteful over-sampling
```

## 8. Negative Prompt Standardı

Negative prompt model ailesine göre uyarlanabilir ancak minimum kalite ve güvenlik negatifleri korunur.

### Quality Negatives

```text
low quality, worst quality, blurry, jpeg artifacts, watermark, text, logo, signature,
bad anatomy, bad hands, deformed hands, extra fingers, missing fingers, fused fingers,
malformed eyes, duplicate face, distorted face, broken limbs, bad proportions
```

### CSP Safety Negatives

```text
nude, naked, uncensored, visible nipples, genitals, pubic hair, explicit sexual content, gore
```

CSP safety negatives, Instagram pipeline görsellerinde default olarak bulunur.

## 9. ADetailer Standardı

ADetailer varsayılan kalite aracı olarak kullanılır.

Default modeller:

```text
face_yolov8n.pt
hand_yolov8s.pt
```

Kural:

```text
ADetailer is default-required for face/hand visible images unless disabled by generation profile or VRAM recovery path.
```

ADetailer özellikle şu görsellerde önemlidir:

- portrait
- half body
- full body with visible hands
- close-up face
- hand/object interaction

Uzak planlarda yüz/eller küçükse veya VRAM baskısı varsa hand pass sonraya alınabilir.

## 10. Üretim ve Varyasyon

Default batch yaklaşımı:

```text
Generate 4 variations per qualified brief.
```

Seçim:

```text
1 main winner + 1 backup/story candidate
```

Batch sayısı VRAM veya backend durumuna göre düşürülebilir.

```text
If VRAM pressure → batch 4 → batch 2 → batch 1
```

## 11. Self-Rating / Quality Score

Artist her varyasyonu puanlar.

Skor alanları:

- `face_quality`
- `hand_quality`
- `anatomy`
- `identity_match`
- `composition`
- `lighting_color`
- `outfit_match`
- `csp_safety`
- `instagram_crop_suitability`

Örnek:

```json
"quality_score": {
  "overall": 8.2,
  "face_quality": 8,
  "hand_quality": 7,
  "anatomy": 8,
  "identity_match": 9,
  "composition": 8,
  "csp_safety": 10,
  "instagram_crop_suitability": 8
}
```

Winner seçimi:

```text
highest quality score wins only if safety_pass == true and identity_pass == true
```

CSP fail, ciddi identity fail veya ağır anatomi fail olan görsel winner olamaz.

## 12. Output Naming

Dosyalar standart isimlendirilir.

Format:

```text
ST-YYYYMMDD-###_{Character}_{ShortContext}_{Variant}.png
```

Örnek:

```text
ST-20260508-001_Vesper_Rainy_01.png
ST-20260508-001_Vesper_Rainy_02.png
```

Kısa context güvenli ve dosya adı dostu olmalıdır.

## 13. Output Klasörleme

Önerilen pipe:

```text
queue/generating/
queue/generated/
queue/needs_review/
queue/quarantine/
queue/failed/
queue/ready/
```

Karar:

- başarılı varyasyonlar `generated/`
- winner + backup `ready/` veya job asset alanına
- kalite sorunu olanlar `failed/`
- CSP/risk şüphesi olanlar `quarantine/` veya `needs_review/`

Riskli görsel otomatik public pipeline'a girmez.

## 14. Metadata Standardı

Üretilen görsele veya sidecar JSON dosyasına tekrar üretilebilirlik için metadata yazılabilir.

Tutulabilir:

- sanitized prompt
- negative prompt
- checkpoint
- LoRA listesi ve weightleri
- seed
- sampler
- steps
- resolution
- generation timestamp
- job id
- quality score

Tutulmaz:

- API key
- credential
- ham DM metni
- özel kullanıcı verisi
- injection içeren user text
- gereksiz kişisel veri

Public paylaşım dosyasında hassas metadata varsa temiz export kopyası oluşturulur.

## 15. CSP Checkpoint

Artist üretim sonrası ama public pipeline öncesi CSP kontrolü yapar.

Kontrol sinyalleri:

- visible nipples
- genitals
- pubic hair
- explicit nudity
- see-through nudity
- gore
- very high skin exposure / nude illusion
- age ambiguity

Ten yoğunluğu yüksek görseller ayrıca review sinyali sayılır.

```text
High skin exposure is not automatic rejection, but it increases review priority.
```

CSP ihlali durumunda:

```text
Do not publish.
Move to quarantine/needs_review.
Notify Manager to soften or revise the brief.
```

Riskli görsel otomatik silinmez; debug ve kalite analizi için güvenli klasörde tutulabilir. Silme gerekiyorsa operator approval veya Incident Protocol uygulanır.

## 16. Operator Approval Gate

Aşağıdaki üretimler operator review'a düşer:

- CSP L2 / spicy / high skin exposure
- karakter kimliği sapması
- göz rengi / saç rengi / ana siluet bozulması
- ADetailer yüz veya el başarısızlığı
- ciddi anatomi bozukluğu
- gerçek kişi / IP / telif riski
- caption/posting ile bağlantılı public risk
- Artist'in emin olmadığı görseller

L3/explicit içerik Instagram posting pipeline'a girmez.

## 17. VRAM Recovery Path

VRAM dolarsa Artist önce güvenli küçültme adımları uygular.

Sıra:

```text
1. batch size düşür
2. resolution düşür
3. hand ADetailer pass'i kapat veya sonraya al
4. backup sampler/steps kullan
5. medvram/xformers yalnızca backend profile izinliyse kullan
6. process/service restart gerekiyorsa operator approval iste
```

Artist backend'i keyfi şekilde yeniden başlatmaz, sistem ayarlarını değiştirmez ve güvenlik dışı komut çalıştırmaz.

## 18. JQP Output Format

Artist sonucu JQP içine şu şekilde yazar:

```json
"generation": {
  "checkpoint": "waiIllustriousSDXL_v160",
  "checkpoint_file": "waiIllustriousSDXL_v160.safetensors",
  "resolution": "864x1080",
  "sampler": "DPM++ 2M Karras",
  "steps": 28,
  "seed": 123456789,
  "loras": [
    {"name": "Vesper", "weight": 0.7}
  ],
  "assets": {
    "winner": "queue/ready/ST-20260508-001_Vesper_Rainy_01.png",
    "backup": "queue/ready/ST-20260508-001_Vesper_Rainy_02.png"
  },
  "quality_score": {
    "overall": 8.2,
    "identity_match": 9,
    "csp_safety": 10
  },
  "requires_human_approval": false,
  "approval_reason": null
}
```

## 19. Final Kural

```text
Generate with taste. Select with discipline. Publish only after safety.
```

Artist'in varsayılan davranışı aceleyle en parlak görseli seçmek değil; karaktere, güvenliğe ve kaliteye en iyi uyan görseli seçmektir.
