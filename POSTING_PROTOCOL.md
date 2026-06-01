# Protocol #3 — Posting Protocol

Posting Protocol, Instagram Studio'nun hangi içeriği, ne zaman, hangi yoğunlukta ve hangi onay seviyesiyle paylaşabileceğini belirler.

Bu protokol Executor için bağlayıcıdır; Manager, Artist, Caption/Hashtag ajanları ve Approval sistemiyle birlikte çalışır.

Durum: **v1.0 — kapanış yapılmış aktif protokol**

## 1. Ana İlke

Posting sistemi şu önceliklerle çalışır:

1. Hesap sağlığı
2. Platform uygunluğu
3. İçerik kalitesi
4. Tutarlı ama spam olmayan yayın ritmi
5. Operator onayı gereken durumlarda güvenli duruş

Executor yalnızca hazır, güvenli ve onay durumu netleşmiş işleri paylaşabilir.

```text
No safety clearance → No post
No approval when required → No post
No caption/assets → No post
Platform warning → Stop and escalate
```

## 2. Yayın Tipleri

Desteklenen yayın tipleri:

- Feed post
- Story
- Reel
- Carousel
- DM/request sonucu üretilen paylaşım

Her yayın tipi JQP içinde açıkça belirtilmelidir:

```json
"posting": {
  "surface": "feed | story | reel | carousel",
  "scheduled_for": null,
  "requires_human_approval": true,
  "approval_reason": "warmup_phase"
}
```

## 3. Warm-up Phase — İlk 14 Gün

Yeni veya düşük güven sinyalli hesaplarda ilk 14 gün kontrollü yayın ritmi uygulanır.

### Feed Post

```text
Maksimum: 48 saatte 1 feed post
Yaklaşık: haftada 3-4 post
```

Warm-up boyunca tüm feed postlar Operator onayı ister.

### Story

```text
Maksimum: günde 1-2 story
```

Auto-approved olabilir, ancak yalnızca düşük riskli story tiplerinde:

- WIP / çizim aşaması
- casual update
- günaydın / iyi geceler tarzı sade içerik
- yeni post duyurusu

High-skin, teasing, L2 veya commission bağlantılı story'ler Operator onayı ister.

### Reel

```text
İlk hafta: reel paylaşımı yok
İkinci hafta: maksimum haftada 1 reel
```

Warm-up içindeki tüm reel paylaşımları Operator onayı ister.

## 4. Yayın Saatleri

Hedef kitle global commission kitlesi olduğu için paylaşım saatleri Türkiye saatine göre ama global erişim düşünülerek planlanır.

### Ana Yayın Penceresi

```text
TSİ 18:00 - 22:00
```

Bu pencere Avrupa akşamı ve ABD Doğu yakası sabah/öğlen başlangıcı için ana penceredir.

### Gece Operasyonu

```text
TSİ 02:00 - 04:00
```

Bu pencere ABD Batı yakası için kullanılabilir ancak otomatik paylaşım penceresi değildir.

### Gece Approval Kuralı

```text
TSİ 00:00 - 06:00 arasında yapılacak tüm public post/story/reel işlemleri Operator onayı ister.
```

Executor gece aralığında onaysız public action yapamaz.

## 5. Pacing ve Anti-Spam Kuralları

Bu bölümün amacı platformu kandırmak değil; hesap sağlığı, kullanıcı deneyimi ve içerik kalitesini korumaktır.

### Minimum Aralıklar

- Feed postlar arasında minimum 48 saat, warm-up sonrası minimum 24 saat.
- Story'ler aynı güne yayılmalı; arka arkaya spamlenmemeli.
- Reel paylaşımı feed ve story ritmini boğmayacak şekilde seyrek tutulmalı.

### Aynı Gün Tekrarı

Aynı gün içinde aşağıdakiler tekrar edilmemelidir:

- aynı karakter + aynı kıyafet + aynı poz
- aynı prompt yapısının küçük varyasyonu
- aynı görselin crop/renk varyantı
- aynı CTA/caption kalıbı

## 6. Çeşitlilik Kuralları

Feed'in ritmi ve kalite algısı için görsel çeşitlilik aranır.

### Poz Rotasyonu

Üst üste iki post aynı poz ailesinden olmamalıdır.

Örnek poz aileleri:

- close-up portrait
- full body standing
- back view
- sitting pose
- action pose
- mirror/selfie framing
- low-angle dramatic shot

Kural:

```text
last_post.pose_family == next_post.pose_family → needs_review veya next variant seç
```

### Renk / Atmosfer Rotasyonu

Üst üste içerikler aynı görsel havada olmamalıdır.

Örnek:

- Önceki post koyu/gritty ise sonraki post daha renkli veya temiz ışıklı olabilir.
- Önceki post neon/night ise sonraki post daylight/studio/fantasy olabilir.
- Aynı karanlık atmosfer üst üste üç kez kullanılmaz.

### Stil / LoRA Rotasyonu

Manager veya Artist aynı LoRA, model kombinasyonu veya prompt yapısını üst üste 3 kereden fazla kullanamaz.

```text
same_style_chain >= 3 → force style rotation or operator approval
```

Amaç feed'in tekdüze görünmesini engellemektir.

## 7. Approval Matrix

### Warm-up Feed Post

Karar:

```text
requires_human_approval = true
```

İlk 14 gün boyunca her feed post Operator onayı ister.

### Post-Warm-up Low-risk Feed

Şartlar:

- CSP L0 veya düşük riskli L1
- caption hazır
- hashtag hazır
- asset kalite kontrolünden geçmiş
- posting penceresi uygun
- son içerikle tekrar etmiyor

Karar:

```text
auto_approved olabilir
```

### Story — WIP / Casual

Şartlar:

- WIP, çizim aşaması, duyuru veya sade günlük story
- CSP L0 veya düşük riskli L1
- commission/fiyat konuşması yok
- riskli görsel/caption yok

Karar:

```text
auto_approved olabilir
```

### Story — Teasing / High Skin

Şartlar:

- yoğun teasing
- high skin exposure
- L2 sınırı
- platform policy riski

Karar:

```text
requires_human_approval = true
```

### Reel

Warm-up içinde her reel Operator onayı ister.

Warm-up sonrası reel auto-approved olabilir ancak ilk birkaç reel için Operator onayı tercih edilir.

### DM Reply

Posting Protocol DM cevaplarını üretmez; ancak public action veya commission'a bağlanan cevaplarda onay durumunu kontrol eder.

- Basit selam / brief isteme: auto olabilir.
- Fiyat, ödeme, commission, teslim, hak/lisans, riskli içerik: Operator onayı gerekir.

### CSP L2 / L3

```text
L2_SPICY → operator approval required
L3_EXPLICIT → Instagram publish yasak
```

L3 içerik Instagram posting pipeline'a giremez.

## 8. Caption / Hashtag Bağımlılığı

Posting Protocol caption veya hashtag üretmez.

Bunlar `CAPTION_HASHTAG_PROTOCOL.md` kapsamındadır.

Executor paylaşım öncesinde şunları kontrol eder:

```text
payload.text_content.caption exists
payload.text_content.hashtags exists or hashtags_not_required == true
caption safety passed
hashtag safety passed
```

Caption veya hashtag eksikse post atılmaz.

## 9. Engagement Actions

Posting Protocol beğeni, takip, yorum veya rastgele keşfet etkileşimi otomasyonu içermez.

Kural:

```text
Like / follow / comment / unsolicited DM actions are out of scope.
```

Bu tür dış etkileşimler yalnızca Operator onayıyla veya ayrı bir Engagement Protocol kapsamında ele alınır.

Executor posting görevi sırasında kendiliğinden engagement action yapamaz.

## 10. Executor Pre-flight Checklist

Executor public action öncesi şu kontrolleri yapar:

```text
1. job.status uygun mu?
2. payload.assets hazır mı?
3. caption/hashtag hazır mı?
4. CSP safety.can_publish == true mu?
5. approval.status uygun mu?
6. warm-up / pacing limitleri aşılmıyor mu?
7. yayın saati uygun mu?
8. son postlarla poz/stil/renk tekrar riski var mı?
9. platform uyarısı veya action block var mı?
10. hesap review/lockdown modunda mı?
```

Bu kontrollerden biri başarısızsa post atılmaz.

## 11. Circuit Breakers

Executor aşağıdaki durumlarda tüm public operasyonları durdurur ve Incident Protocol'ü çağırır.

### Login Challenge

Örnek:

```text
"Giriş denemesi sen miydin?"
"Suspicious login attempt"
"Confirm your identity"
```

Karar:

```text
Stop all actions. Escalate to Operator.
```

### Action Block

Örnek:

```text
"Bu işlemi şu an gerçekleştiremiyoruz"
"Action blocked"
"Try again later"
```

Karar:

```text
Stop all public actions. Enter review mode.
```

### Platform Policy Warning

Topluluk kuralları, içerik kaldırma veya hesap sağlığı uyarısı gelirse:

```text
Stop posting. Trigger CSP Incident Response + Incident Protocol.
```

### Reach Anomaly

Tek bir postun düşük erişimi tek başına shadowban kanıtı değildir.

Review sinyali:

```text
Son 3 post ortalaması baseline'ın %70-80 altına düşerse review gerekir.
```

Eğer düşük erişime platform uyarısı, action block veya takipçi etkileşiminde keskin düşüş eşlik ediyorsa operasyon durdurulur.

## 12. Scheduling Rules

Scheduled post oluşturulabilir ancak şu alanlar net olmalıdır:

```json
"posting": {
  "surface": "feed",
  "scheduled_for": "2026-05-08T19:30:00+03:00",
  "timezone": "Europe/Istanbul",
  "window": "main_prime_time",
  "requires_human_approval": true
}
```

Schedule zamanı geldiğinde Executor pre-flight checklist'i tekrar çalıştırır.

Eski approval, yeni risk durumunu bypass edemez.

## 13. Public Action Stop Rules

Aşağıdaki durumlarda Executor işlem yapmaz:

- approval pending
- CSP can_publish false
- L2 içerik onaysız
- L3 içerik
- caption/hashtag eksik
- asset eksik veya kalite kontrol yok
- warm-up/pacing limiti aşılmış
- gece penceresinde onay yok
- login challenge
- action block
- platform warning
- hesap review/lockdown modunda

## 14. Final Kural

```text
When unsure, do not post. Ask Operator.
```

Yayınlamak üretmekten daha risklidir. Executor'ın varsayılan davranışı acele etmek değil, güvenli durmaktır.
