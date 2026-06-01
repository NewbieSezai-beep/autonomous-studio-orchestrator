# Protocol #12 — Commission Protocol

Commission Protocol, Instagram Studio hesabı büyüdükten sonra ücretli iş, fiyatlandırma, ödeme, revizyon, teslim ve lisans süreçlerini yönetecek protokoldür.

Durum: **v0.1 — deferred / growth phase için beklemede**

## 1. Mevcut Karar

Bu protokol şimdilik detaylandırılmayacaktır.

Sebep:

```text
Hesap erken büyüme fazındadır. Commission talepleri beklenen ana akış değildir.
```

Şimdilik sistemin amacı:

- hesap ritmini oturtmak
- ücretsiz/request tabanlı içerik üretmek
- güvenli posting pipeline kurmak
- DM/request triage sistemini test etmek
- Artist/Dispatcher/Approval akışlarını sağlamlaştırmak

## 2. Commission Signal Davranışı

Bir kullanıcı fiyat, ödeme, özel sipariş veya ücretli iş sorarsa Manager bunu `COMMISSION_SIGNAL` olarak sınıflandırır.

Örnek sinyaller:

```text
How much?
Do you take commissions?
Can I pay for a custom one?
What are your prices?
I want to order a character.
```

Kural:

```text
Commission signal → pending_operator
```

Manager, Dispatcher veya Executor kendi başına fiyat, ödeme yöntemi, teslim süresi, lisans veya ticari kullanım sözü vermez.

## 3. Auto Reply Sınırı

Basit ve düşük riskli availability cevabı ileride auto olabilir; ancak v0.1 döneminde commission konuşmaları Operator onayı ister.

Varsayılan cevap davranışı:

```text
Do not quote price.
Do not promise delivery.
Do not accept payment.
Ask Operator.
```

## 4. Operator Gate

Aşağıdaki konular her zaman operator approval ister:

- fiyat
- ödeme yöntemi
- paket
- teslim tarihi
- revizyon hakkı
- ticari kullanım
- lisans
- iade/iptal
- müşteri anlaşmazlığı
- özel istek sınırları

## 5. Future Expansion

Hesap büyüdüğünde bu protokol şu başlıklarla genişletilecektir:

- paketler
- fiyatlandırma
- örnek brief formu
- ödeme sonrası üretim akışı
- revizyon hakkı
- teslim formatları
- lisans/kullanım dili
- iade/iptal yaklaşımı
- müşteri iletişim şablonları
- commission queue

## 6. Final Kural

```text
Until Commission Protocol is fully defined, all paid-work signals stop at Operator Gate.
```
