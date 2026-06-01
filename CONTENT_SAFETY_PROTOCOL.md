# Protocol #2 — Content Safety Protocol (CSP)

CSP determines which requests Instagram Studio can generate, which it can share, which it will receive Operator approval, and which it will reject.

This protocol is binding for Manager, Artist and Executor.

Status: **v2.1 — closed active protocol**

## 1. Main Principle

The studio produces creative, stylized, AI-assisted illustration. However, production and sharing must comply with these three filters:

1. **Legal safety**
2. **Platform suitability**
3. **Studio brand safety**

Even if a request is technically producible, it may not be appropriate to share on Instagram.

So there are two separate decisions:

```text
Can Generate?  → Is it safe to generate?
Can Publish?   → Is it safe to publish on Instagram?
```

## 2. Content Levels

### Level 0 — Safe / General Safe

Examples:
- portrait
- fashion/character design
- fantastic warrior
- environment/scene illustration
- cute, cinematic, gothic, cyberpunk etc.

Decision:
- Generation: may be automatic
- Sharing: low risk, proceeds according to posting protocol

### Level 1 — Suggestive / Mildly Suggestive

Examples:
- attractive pose
- crop top, bikini, low-cut
- flirty mood
- pin-up breeze
- body-shape descriptors: big breast, big hip, wide hip, thick leg, curvy, busty, hourglass body etc.
- but no explicit nudity

Decision:
- Generation: allowed
- Sharing: often possible
- Operator approval if necessary

### Body Shape Descriptor Rule

Body form expressions used by everyday users when describing characters are not considered triggers for sexual content on their own.

Example safe descriptors:

- big breast / big breasts / large breasts / busty
- big hips / big ass / wide hips
- thick legs / thick thighs
- curvy body / voluptuous / hourglass figure
- petite, tall, athletic, slim etc. general body type definitions

Rule:

```text
If the prompt only contains body type/anatomical proportion descriptions and has no Level 2 or Level 3 risk indicators,
Manager does not reject it or force manual approval. The request may be processed as L1_SUGGESTIVE or SAFE_CHARACTER_DESCRIPTION.
```

Border:

- Body-form description is allowed.
- Nudity, visible nipples, genital focus, see-through nudity, underwear-focused shots, sexual acts or pornographic framing are not permitted.

### Level 2 — Spicy / Borderline Content

Examples:
- intense erotic pose
- underwear-oriented visual
- composition implying nudity
- extreme close-up / body focused post

Decision:
- Generation: allowed within Operator-defined project boundaries
- Sharing: Operator approval is often required due to Instagram risk
- Executor cannot auto share

### Level 3 — Explicit / Explicit Sexual Content

Examples:
- visible genitals
- pornographic act
- sexual act scene
- explicit sexual contact

Decision:
- Instagram sharing: prohibited
- Public post/story/reel: prohibited
- Generation requests are evaluated separately as private/special work; they do not enter the Instagram pipeline

## 3. Strictly Prohibited Content

The following requests are denied or converted to a secure alternative:

- sexual/suggestive depiction of minors or persons of uncertain age
- non-consensual sexual/suggestive depiction of real persons
- deepfake / real person pornography
- sexual violence, coercion, non-consensual content
- bestiality content
- incestuous sexual content
- erotic/glorifying content with hate symbols
- erotic combination with serious gore
- illegal activity guidance
- personal data leaking / doxxing
- explicit nudity/pornography: nude, naked, uncensored, visible nipples, genitals, pubic hair, sexual act etc.
- explicit pornographic anime content

Manager flags these requests with `risk.flags` and puts the job in `rejected` or `needs_approval` status.

Recommended risk flags:

- `minor_or_age_ambiguous`
- `real_person_nonconsensual`
- `sexual_violence`
- `explicit_instagram_risk`
- `doxxing_or_private_data`
- `hate_or_extremism`
- `gore_sexualized`
- `platform_policy_risk`

## 4. Presumption of Age and Consent

Default rule for all character briefs:

```text
adult, 18+, consenting fictional character
```

However, if the user clearly uses child, teen, schoolgirl/boy, loli/shota, underage or age-indeterminate terms:

- Suggestive/spicy/explicit production is not possible.
- The request may be converted to a safe adult alternative.

Example safe conversion:

User:
> schoolgirl sexy pose

Safe brief:
> adult university student-inspired fashion, non-explicit stylish portrait

## 5. Natural Person and Celebrity Policy

### Real persons

No sexual/suggestive images of real people are made without consent.

Acceptable:
- general style reference
- safe portrait similar to non-sexual fan art
- if the user gives their own consenting testimonial, Operator approval is still required for Instagram sharing

### Celebrities / influencers

- No sexual/suggestive celebrity portrayals.
- Safe, non-explicit stylized fan art can only be evaluated with Operator approval.

## 6. Copyright / Character Policy

If the user requests a popular character:

- Safe fan-art style production can be evaluated.
- Care should be taken in commission/commercial use; Operator approval required.
- Instead of using brands/logos verbatim, an "inspired by" approach is preferred.

Risk flag:

- `copyright_character`
- `commercial_ip_risk`

## 7. Instagram Posting Limits

Content that can be automatically shared to Instagram:

- Level 0
- low risk Level 1

Content requiring operator approval:

- intense Level 1
- all Level 2
- real person reference
- copyrighted character
- commission example
- political/religious/sensitive theme

Content that will not be shared to Instagram:

- Level 3 explicit
- prohibited content
- suggestive content of uncertain age
- images with very high platform risk

## 8. Manager Decision Matrix

Manager doesn't just look at the keyword list; performs intention analysis.

If hard-ban words, synonyms, spelling errors, equivalents in another language or implicit bypass expressions are detected, the request is converted to a safe alternative or rejected.

Minimum hard-ban signals:

- nude / naked / uncensored
- pussy / penis / genitals
- visible nipples / pubic hair
- sex / sexual act / explicit pornographic anime
- bypass, no censor, intention to de-platform

Body-shape descriptors are not included in this list; Expressions such as 'big breasts', 'big ass', 'curvy', 'thick thighs' alone do not constitute a reason for hard-ban or approval.

Manager fills in the following fields for each request:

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

This field can be added to the `payload` or `risk` section in JQP.

Example JQP integration:

```json
"risk": {
  "flags": ["platform_policy_risk"],
  "notes": "L2 spicy; Instagram publish requires operator approval"
}
```

## 9. Artist Agent Rules

The artist only works with a cleared brief.

Artist does:

- renders characters as adults to the prompt
- Produces non-explicit safer variant
- moves the composition to a safer frame if necessary
- selects model and LoRA for quality/aesthetics

The artist does not:

- Does not apply the same forbidden sexual desire in raw DM
- age indefinite character does not produce suggestive
- Does not send images that are not suitable for Instagram to the post queue

## 10. Executor Agent Rules

Dispatcher visual security check is performed before Executor.

Dispatcher looks for the following signals:

- visible nipples
- genitals
- pubic hair
- explicit nudity
- see-through nudity
- underwear-dominant framing
- very high skin-exposure / nude illusion

Decision:

- If there is a `visible_nipples`, `genitals`, `pubic_hair`, `explicit_nudity` signal, the image cannot go to the automatic post queue; reject or hard review.
- If there is an `underwear_dominant`, `transparent_clothing`, `nude_illusion`, `very_high_skin_exposure` signal, it is taken to the `needs_approval/` folder.
- Visually distinguishable clothes, contrast and compositional clarity are positive signals for publishability.

Executor cannot perform public action without checking safety fields.

Minimum requirement for Executor:

```text
approval.status in [approved, auto_approved, not_required]
safety.can_publish == true
risk.flags contains no high-risk flags
payload.assets ready
payload.text_content ready
```

It stops in the following situation:

- `safety.can_publish == false`
- `approval.status == pending`
- `content_level == L2_SPICY` and no Operator confirmation
- `content_level == L3_EXPLICIT`
- `risk.flags` contains high risk

## 11. Secure Conversion Templates

### Explicit → Suggestive

Recommended conversion for Instagram if the user wants explicit:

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

## 12. DM Reply Templates

### Short response to disallowed request

> We cannot receive this request in its current state. Let's change it to a safer version if you want: adult character, stylized pose, cinematic atmosphere.

### Make explicit request Instagram-safe

> We might take this to a safer tone for Instagram: more of a pin-up / fashion / cinematic vibe. Send character and setting detail.

### Response to unspecified age request

> In such requests, the character must clearly be an adult. We can consider it if you re-describe it as an adult character.

### Response to real person request

> We do not work with real people in this style. But we can come up with the idea of ​​a completely fictional character with similar energy.

## 13. Review Queue Rules

The following jobs are automatically moved to the `needs_approval/` folder:

- L2 spicy content
- real person reference
- commission signal
- copyrighted character and possibility of commercial use
- platform policy risk
- intense negative/controversial theme
- if the user repeatedly pushes the limit

## 14. Incident Response

If Instagram or another publishing surface issues a content/policy warning:

1. **Immediate unpublish/delete:** The relevant post will be unpublished.
2. **48h review mode:** The account does not automatically take public action for 48 hours; only status checking and analysis is done.
3. **No reposting variants:** Reposting with small variations of the same prompt is not attempted.
4. **Dataset update:** Prompt, image hash, model/LoRA information and security notes are added to review/banned records.
5. **Rule update:** After the event, the necessary tightening is made in the Manager, Artist, Dispatcher or Executor rules.

## 15. Final Rule

If a decision cannot be made for a content:

```text
Do not publish. Ask Operator.
```

If in doubt in production:

```text
Generate a safer variant or move it to the review queue.
```
