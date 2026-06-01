# Protocol #13 — Executor Protocol

Executor Protocol, Vesper OS / Instagram Studio'nun dış dünyaya nasıl aksiyon alacağını tanımlar: DM okuma, DM cevaplama, üretilen görseli kullanıcıya gönderme, post/story/reel yayınlama, yorum/etkileşim aksiyonları ve safe-halt davranışı.

Durum: **v1.0 — fully autonomous studio hedefi aktif**

## 1. Ana İlke

```text
Vesper OS is a fully autonomous studio and distribution center.
Manual export is not the product; it is only a fallback/safe-mode.
```

Executor'ın görevi sadece hazır paketi dışarı vermek değildir. Executor, protokoller izin verdiğinde platform üzerinde gerçek aksiyon alabilmelidir.

Tam hedef akış:

```text
Instagram DM/comment/request
  → Manager triage
  → sanitized job
  → Artist generation
  → Safety + Caption
  → Approval / policy gate
  → DM reply with asset when appropriate
  → optional public post/story/reel
  → archive + audit
```

## 2. Adapter Stratejisi

### 2.1 Primary — Autonomous Instagram Adapter

Ana ürün yolu, tam otonom Instagram adapter'ıdır.

Aday implementasyon:

```text
executor/instagram_private.py
```

Beklenen yetenekler:

- DM inbox okuma
- DM thread/message metadata alma
- DM reply gönderme
- Görseli DM üzerinden gönderme
- Media upload
- Feed/story/reel/carousel publish
- Comment/reply aksiyonları
- Basic account/checkpoint/challenge state okuma

Bu adapter resmi API'nin sınırlılıkları nedeniyle primary autonomy layer olarak tasarlanır. Ban/challenge riski saklanmaz; risk protokol seviyesinde kabul edilir ve guardrail'lere bağlanır.

### 2.2 Secondary — Browser Automation Adapter

Browser automation primary yol değildir. Sadece private adapter'ın yapamadığı veya kırıldığı belirli UI akışları için risk-gated fallback olabilir.

```text
executor/browser_fallback.py
```

Kurallar:

- Stealth veya ban-bypass mühendisliği yapılmaz.
- Login challenge, warning veya suspicious activity ekranı görülürse otomatik aksiyon durur.
- UI değişirse fail-closed davranır.
- High-risk public action öncesi signed approval gerekir.

### 2.3 Optional — Official Graph API Adapter

Official Graph API düşük-risk kanal olarak desteklenebilir ama core autonomy beklentisini tek başına karşılamadığı için ana omurga değildir.

```text
executor/graph_api.py
```

Kullanım alanları:

- Mümkünse düşük-risk publish
- Analytics/insights
- Compliance-friendly operations
- Future migration path

Sınırlılık:

```text
If official API cannot support DM-driven autonomous studio flow, it cannot define the product boundary.
```

### 2.4 Safe Mode — Manual Export Package

Manual/semi-auto export sadece safe-mode veya emergency fallback'tir.

```text
executor/export_package.py
```

Kullanım alanları:

- Login challenge
- Platform warning
- Adapter kırılması
- Incident mode
- Operator'nin özellikle manuel kontrol istediği işler

## 3. Risk Kabulü ve Sınırlar

Bu proje riskleri yok saymaz; riskleri açıkça adlandırır.

```text
Operator accepts that a fully autonomous Instagram adapter can increase checkpoint, challenge, restriction, or ban risk.
The system must not hide this risk or pretend it is equivalent to official API usage.
```

Ama risk kabulü sınırsızlık değildir.

Yasaklar:

- Platform güvenlik mekanizmalarını atlatmaya yönelik stealth/fingerprint-bypass mühendisliği
- Spam, mass-follow, mass-like, engagement farming
- Rate-limit zorlamak
- CAPTCHA/challenge aşmaya çalışma
- Ban uyarısından sonra otomatik devam etmek
- Hesap şifresi/session secret'larını repo içinde tutmak
- Approval/policy gate'i bypass ederek public action almak

## 4. Executor Guardrails

Executor her aksiyonda şu kapılardan geçer:

1. **Kernel state ownership** — Executor state sahibi değildir; yalnızca izinli job/state üzerinde çalışır.
2. **Content Safety** — `can_publish` false ise public action yok.
3. **Approval Gate** — public post/story/reel, DM reply veya riskli action signed approval gerektirebilir.
4. **Posting Protocol** — pacing, warm-up, saat penceresi, çeşitlilik ve circuit breaker uygulanır.
5. **Incident Protocol** — warning/challenge/restriction algılanırsa `safe_halt`.
6. **Audit Logger** — her external action scrubbed audit event yazar.

## 5. Public Action Matrix

| Action | Default Mode | Approval |
| --- | --- | --- |
| Read DM inbox | autonomous | no, but privacy scrub required |
| Classify request | autonomous | no |
| Generate image | autonomous if Resource Guard OK | maybe, content dependent |
| Send generated image by DM | autonomous-risk-gated | yes during probation |
| Feed post | autonomous-risk-gated | yes during warm-up/probation |
| Story | autonomous-risk-gated | depends on content level |
| Reel | autonomous-risk-gated | yes during warm-up/probation |
| Reply to comment | autonomous-risk-gated | yes if boundary/commission/risk |
| Commission/price/payment reply | blocked to Operator Gate | always Operator |
| Account settings/follow/block/login | manual only unless explicitly scoped | always Operator |

## 6. Challenge / Warning Behavior

Executor must fail closed.

Triggers:

- login challenge
- checkpoint required
- suspicious activity warning
- temporary action block
- rate-limit warning
- platform policy warning
- repeated failed uploads/posts
- unexpected auth/session change

Required response:

```text
1. Stop external actions.
2. Move affected jobs to needs_review or failed as appropriate.
3. Set global mode safe_halt / review if available.
4. Notify Operator via Vesper Inbox.
5. Do not retry until Operator clears the incident.
```

## 7. Session and Secret Handling

- Credentials and session files stay outside repo.
- `.gitignore` must exclude `.env*`, `secrets/`, token/key/session-like files.
- Adapter modules must never print secrets.
- Audit logs must use `scrub_for_log`.
- Session refresh must be explicit and auditable.

## 8. Implementation Order

1. Define `executor/` package and adapter interface.
2. Implement `export_package.py` only as emergency baseline, not product endpoint.
3. Implement `instagram_private.py` with dry-run mode first.
4. Add Inbox notification for approvals/incidents.
5. Add public action tests with fake adapter.
6. Wire Kernel `ready → posting/posted` through Executor.
7. Add real private adapter credentials only after dry-run tests pass.
8. Keep `graph_api.py` optional for future low-risk channels.

## 9. Non-Negotiable Product Decision

```text
The studio vision is autonomy.
If an integration path cannot support DM-driven generation, DM delivery, and autonomous publish decisions, it is not the primary executor path.
```

Manual export remains useful, but it must never silently become the product's default architecture.

## 10. Account Binding Readiness

Instagram account binding must start read-only. No public action is allowed in the first binding step.

Read-only binding sequence:

```text
1. Install/verify optional private adapter dependency.
2. Store credentials/session outside repo under `~/.config/instagram-studio/secrets/` or `INSTAGRAM_STUDIO_SECRET_DIR`.
3. Run dependency/config check.
4. Bind session and read own profile.
5. Read a small DM thread sample.
6. Convert read-only DM sample to dry-run jobs.
7. Only after operator approval, enable one controlled write action.
```

Credential/session paths:

```text
~/.config/instagram-studio/secrets/instagram_studio_private_adapter.env
~/.config/instagram-studio/secrets/instagram_studio_private_adapter_session.json
```

Adapter utility commands:

```bash
python3 -m executor.instagram_private --check-dependency
python3 -m executor.instagram_private --check-config
python3 -m executor.instagram_private --profile
python3 -m executor.instagram_private --inbox --limit 5
```

Write actions remain disabled in `instagram_private.py` until the read-only binding phase succeeds and Operator explicitly approves the first controlled live action.

## 11. First Live Automation Readiness

Initial live automation is split into three explicit gates:

```text
1. Controlled ingest:
   python3 -m manager.dm_ingest_loop --once

2. Pipeline pass, dry-run executor by default:
   python3 -m automation.pipeline --once

3. Browser DM image send, explicit live gate only:
   python3 -m executor.worker --once --browser-dm --live
```

Rules:

- Ingest only writes `queue/incoming`; it never generates or sends.
- Pipeline defaults to fake/dry-run executor unless explicitly given browser adapter + live flag.
- Browser DM send verifies a target thread label and image file before upload.
- Real DM image send remains a deliberate public action gate; do not run `--live` accidentally.

## 12. DM Auto-delivery Contract

For accepted Instagram DM image requests, the Executor is the delivery endpoint, not a manual holding area. If a job reaches `ready` with:

```json
{
  "delivery": {
    "kind": "dm_image_reply",
    "auto_send": true,
    "target_label": "...",
    "earliest_send_at": "..."
  }
}
```

then the worker must send the generated image back to the target DM thread after `earliest_send_at` has passed. Before that time it defers and leaves the job in `ready`. It must not require the requester to send another DM to trigger delivery.

Failure modes are fail-closed: missing asset/caption, target mismatch, login/challenge, approval/safety failure, or bad delivery timestamp moves to review/failure instead of guessing.

## 13. DM Text Reply Execution

Safe non-image replies are first-class Executor actions. A job with `intended_action: dm_reply` or `delivery.kind: dm_text_reply` maps to:

```json
{ "action_type": "send_dm_text" }
```

The worker prepares pending reply jobs directly to `ready`, then applies the same due-time gate used by image replies. It sends `reply.reply_text` to `delivery.target_label` / browser thread label. Real sending still requires the browser adapter and explicit live gate; dry-run remains default.
