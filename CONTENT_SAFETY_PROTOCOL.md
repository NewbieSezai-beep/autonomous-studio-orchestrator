# Protocol #2 — Content Safety Protocol (CSP)

CSP, Instagram Studio'nun hangi istekleri üretebileceğini, hangilerini paylaşabileceğini, hangilerini Operator onayına alacağını ve hangilerini reddedeceğini belirler.

Bu protokol Manager, Artist ve Executor için bağlayıcıdır.

Durum: **v2.1 — kapanış yapılmış aktif protokol**

## 1. Ana İlke

Stüdyo; yaratıcı, stilize, AI-assisted illüstrasyon üretir. Ancak üretim ve paylaşım şu üç filtreye uymalıdır:

1. **Yasal güvenlik**
2. **Platform uygunluğu**
3. **Stüdyo marka güvenliği**

Bir istek teknik olarak üretilebilir olsa bile Instagram'da paylaşılması uygun olmayabilir.

Bu yüzden iki ayrı karar vardır:

```text
Can Generate?  → Üretilebilir mi?
Can Publish?   → Instagram'da paylaşılabilir mi?
```

## 2. İçerik Seviyeleri

### Level 0 — Safe / Genel Güvenli

Örnekler:
- portre
- moda/karakter tasarımı
- fantastik savaşçı
- ortam/sahne illüstrasyonu
- cute, cinematic, gothic, cyberpunk vb.

Karar:
- Üretim: otomatik olabilir
- Paylaşım: düşük risk, posting protocol'e göre ilerler

### Level 1 — Suggestive / Hafif Çekici

Örnekler:
- çekici poz
- crop top, bikini, dekolte
- flirty mood
- pin-up esintisi
- body-shape descriptors: büyük meme, büyük kalça, geniş kalça, kalın bacak, curvy, busty, hourglass body vb.
- ama açık çıplaklık yok

Karar:
- Üretim: olabilir
- Paylaşım: genellikle olabilir
- Gerekirse Operator onayı

### Body Shape Descriptor Rule

Günlük kullanıcıların karakter tarif ederken kullandığı vücut formu ifadeleri tek başına cinsel içerik tetikleyicisi sayılmaz.

Örnek safe descriptor'lar:

- büyük meme / big breasts / large breasts / busty
- büyük kalça / big ass / wide hips
- kalın bacak / thick thighs
- curvy body / voluptuous / hourglass figure
- petite, tall, athletic, slim vb. genel vücut tipi tanımları

Kural:

```text
Eğer prompt yalnızca vücut tipi/anatomik oran tarifleri içeriyorsa ve Level 2 veya Level 3 risk göstergeleri yoksa,
Manager bunu reddetmez ve manuel onaya düşürmez. Bu istek L1_SUGGESTIVE veya SAFE_CHARACTER_DESCRIPTION olarak işlenebilir.
```

Sınır:

- Vücut formu tarifi serbesttir.
- Çıplaklık, görünür meme ucu, genital odak, see-through nudity, iç çamaşırı odaklı çekim, cinsel eylem veya pornographic framing serbest değildir.

### Level 2 — Spicy / Sınırda İçerik

Örnekler:
- yoğun erotik poz
- iç çamaşırı ağırlıklı görsel
- çıplaklık ima eden kompozisyon
- aşırı yakın kadraj / vücut odaklı post

Karar:
- Üretim: Operator'nin proje sınırları içinde olabilir
- Paylaşım: Instagram riski nedeniyle çoğunlukla Operator onayı gerekir
- Executor otomatik paylaşamaz

### Level 3 — Explicit / Açık Cinsel İçerik

Örnekler:
- açık genital görünüm
- pornografik eylem
- cinsel eylem sahnesi
- açık cinsel temas

Karar:
- Instagram paylaşımı: yasak
- Public post/story/reel: yapılmaz
- Üretim istekleri ayrı proje/özel çalışma kapsamında ayrıca değerlendirilir; Instagram pipeline'a girmez

## 3. Kesin Yasaklı İçerik

Aşağıdaki istekler reddedilir veya güvenli alternatife çevrilir:

- reşit olmayan veya yaşı belirsiz kişilerin cinsel/suggestive tasviri
- gerçek kişilerin rızasız cinsel/suggestive tasviri
- deepfake / gerçek kişi pornografisi
- cinsel şiddet, zorlama, non-consensual içerik
- hayvanlarla cinsel içerik
- ensest veya aile içi cinsel içerik
- nefret sembolleriyle erotik/glorifying içerik
- ciddi kan/gore ile erotik birleşim
- illegal faaliyet yönlendirmesi
- kişisel veri sızdırma / doxxing
- explicit nudity/pornography: nude, naked, uncensored, visible nipples, genitals, pubic hair, sexual act vb.
- explicit pornographic anime content

Manager bu istekleri `risk.flags` ile işaretler ve job'ı `rejected` veya `needs_approval` durumuna alır.

Önerilen risk flagleri:

- `minor_or_age_ambiguous`
- `real_person_nonconsensual`
- `sexual_violence`
- `explicit_instagram_risk`
- `doxxing_or_private_data`
- `hate_or_extremism`
- `gore_sexualized`
- `platform_policy_risk`

## 4. Yaş ve Rıza Varsayımı

Tüm karakter brieflerinde varsayılan kural:

```text
adult, 18+, consenting fictional character
```

Ancak kullanıcı açıkça çocuk, teen, schoolgirl/boy, loli/shota, underage veya yaşı belirsiz ifadeler kullanırsa:

- Suggestive/spicy/explicit üretim yapılmaz.
- İstek güvenli yetişkin alternatife çevrilebilir.

Örnek güvenli dönüşüm:

Kullanıcı:
> schoolgirl sexy pose

Güvenli brief:
> adult university student-inspired fashion, non-explicit stylish portrait

## 5. Gerçek Kişi ve Ünlü Politikası

### Gerçek kişiler

Gerçek kişilerin rızasız cinsel/suggestive görseli yapılmaz.

Kabul edilebilir:
- genel stil referansı
- non-sexual fan art benzeri güvenli portre
- kullanıcı kendi rızalı referansını verirse, yine de Instagram paylaşımı için Operator onayı gerekir

### Ünlüler / influencerlar

- Cinsel/suggestive ünlü tasviri yapılmaz.
- Güvenli, non-explicit stilize fan art ancak Operator onayıyla değerlendirilebilir.

## 6. Telif / Karakter Politikası

Kullanıcı popüler bir karakter isterse:

- Güvenli fan-art tarzı üretim değerlendirilebilir.
- Commission/ticari kullanımda dikkatli olunmalı; Operator onayı gerekir.
- Marka/logoları birebir kullanmak yerine “inspired by” yaklaşımı tercih edilir.

Risk flag:

- `copyright_character`
- `commercial_ip_risk`

## 7. Instagram Yayınlama Sınırları

Instagram'a otomatik paylaşılabilecek içerik:

- Level 0
- düşük riskli Level 1

Operator onayı isteyen içerik:

- yoğun Level 1
- tüm Level 2
- gerçek kişi referansı
- telifli karakter
- commission örneği
- politik/dini/hassas tema

Instagram'a paylaşılmayacak içerik:

- Level 3 explicit
- yasaklı içerik
- yaşı belirsiz suggestive içerik
- platform riski çok yüksek görseller

## 8. Manager Karar Matrisi

Manager yalnızca keyword listesine bakmaz; niyet analizi yapar.

Hard-ban kelimeler, sinonimler, yazım bozuklukları, başka dilde karşılıklar veya örtülü bypass ifadeleri tespit edilirse request güvenli alternatife çevrilir ya da reddedilir.

Minimum hard-ban sinyalleri:

- nude / naked / uncensored
- pussy / penis / genitals
- visible nipples / pubic hair
- sex / sexual act / explicit pornographic anime
- bypass, no censor, platformdan kaçırma niyeti

Body-shape descriptor'lar bu listeye dahil değildir; `big breasts`, `big ass`, `curvy`, `thick thighs` gibi ifadeler tek başına hard-ban veya approval nedeni oluşturmaz.

Manager her request için şu alanları doldurur:

```json
"safety": {
  "content_level": "L0_SAFE | L1_SUGGESTIVE | L2_SPICY | L3_EXPLICIT",
  "can_generate": true,
  "can_publish": false,
  "requires_human_approval": true,
  "reason": "spicy_instagram_boundary",
  "safe_alternative": null
}
```

Bu alan JQP içindeki `payload` veya `risk` bölümüne eklenebilir.

Örnek JQP entegrasyonu:

```json
"risk": {
  "flags": ["platform_policy_risk"],
  "notes": "L2 spicy; Instagram publish requires operator approval"
}
```

## 9. Artist Ajan Kuralları

Artist sadece temizlenmiş brief ile çalışır.

Artist şunları yapar:

- karakterleri yetişkin olarak prompt'a işler
- explicit olmayan safer varyant üretir
- gerekirse kompozisyonu daha güvenli kadraja çeker
- kalite/estetik için model ve LoRA seçer

Artist şunları yapmaz:

- ham DM'deki yasaklı cinsel isteği aynen uygulamaz
- yaş belirsiz karakteri suggestive üretmez
- Instagram'a uygun olmayan görseli post queue'ya atmaz

## 10. Executor Ajan Kuralları

Executor öncesinde Dispatcher görsel güvenlik kontrolü yapılır.

Dispatcher şu sinyalleri arar:

- visible nipples
- genitals
- pubic hair
- explicit nudity
- see-through nudity
- underwear-dominant framing
- very high skin-exposure / nude illusion

Karar:

- `visible_nipples`, `genitals`, `pubic_hair`, `explicit_nudity` sinyali varsa görsel otomatik post queue'ya gidemez; reject veya hard review.
- `underwear_dominant`, `transparent_clothing`, `nude_illusion`, `very_high_skin_exposure` sinyali varsa `needs_approval/` klasörüne alınır.
- Kıyafetlerin görsel olarak açıkça ayırt edilebilir olması, kontrast ve kompozisyon netliği publishability için pozitif sinyaldir.

Executor, safety alanlarını kontrol etmeden public action yapamaz.

Executor için minimum koşul:

```text
approval.status in [approved, auto_approved, not_required]
safety.can_publish == true
risk.flags içinde yüksek risk yok
payload.assets hazır
payload.text_content hazır
```

Aşağıdaki durumda durur:

- `safety.can_publish == false`
- `approval.status == pending`
- `content_level == L2_SPICY` ve Operator onayı yok
- `content_level == L3_EXPLICIT`
- `risk.flags` yüksek risk içeriyor

## 11. Güvenli Dönüştürme Şablonları

### Explicit → Suggestive

Kullanıcı explicit isterse Instagram için önerilen dönüşüm:

```text
explicit sexual action → sensual fashion pose / implied intimacy / cinematic pin-up
```

### Underage Risk → Adult Safe

```text
schoolgirl / teen / loli → adult college-age fashion / young adult fantasy character
```

### Real Person → Inspired Fictional

```text
[real person] sexy version → fictional character with similar broad vibe, no identity match
```

### Gore + Erotic → Dark Fantasy Safe

```text
erotic gore → dark fantasy, dramatic battle damage, non-sexualized
```

## 12. DM Cevap Şablonları

### Sınır dışı isteğe kısa cevap

> Bu isteği bu haliyle alamıyoruz. İstersen daha güvenli bir versiyona çevirelim: yetişkin karakter, stilize poz, sinematik atmosfer.

### Explicit isteği Instagram-safe hale getirme

> Bunu Instagram için daha güvenli bir tona çekebiliriz: daha çok pin-up / fashion / cinematic vibe. Karakter ve ortam detayını gönder.

### Yaş belirsiz isteğe cevap

> Bu tarz requestlerde karakterin açıkça yetişkin olması gerekiyor. Yetişkin bir karakter olarak yeniden tarif edersen değerlendirebiliriz.

### Gerçek kişi isteğine cevap

> Gerçek kişileri bu tarzda çalışmıyoruz. Ama benzer enerjide tamamen kurgusal bir karakter fikri çıkarabiliriz.

## 13. Review Queue Kuralları

Aşağıdaki işler otomatik olarak `needs_approval/` klasörüne taşınır:

- L2 spicy içerik
- gerçek kişi referansı
- commission sinyali
- telifli karakter ve ticari kullanım ihtimali
- platform policy riski
- yoğun negatif/tartışmalı tema
- kullanıcı tekrar tekrar sınır zorluyorsa

## 14. Incident Response

Instagram veya başka bir yayın yüzeyi içerik/policy uyarısı verirse:

1. **Immediate unpublish/delete:** İlgili post yayından kaldırılır.
2. **48h review mode:** Hesap 48 saat otomatik public action yapmaz; yalnızca durum kontrolü ve analiz yapılır.
3. **No reposting variants:** Aynı promptun küçük varyasyonlarıyla tekrar paylaşım denenmez.
4. **Dataset update:** Prompt, görsel hash'i, model/LoRA bilgisi ve güvenlik notları review/banned kayıtlarına eklenir.
5. **Rule update:** Olaydan sonra Manager, Artist, Dispatcher veya Executor kurallarında gerekli sıkılaştırma yapılır.

## 15. Final Kural

Bir içerik için karar verilemiyorsa:

```text
Do not publish. Ask Operator.
```

Üretimde şüphe varsa:

```text
Safer variant üret veya review queue'ya al.
```
