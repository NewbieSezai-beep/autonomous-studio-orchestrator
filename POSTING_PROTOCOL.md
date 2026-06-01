# Protocol #3 — Posting Protocol

Posting Protocol determines what content Instagram Studio can share, when, with what intensity and with what approval level.

This protocol is binding on the Executor; it works with Manager, Artist, Caption/Hashtag agents and Approval system.

Status: **v1.0 — closed active protocol**

## 1. Main Principle

The posting system works with the following priorities:

1. Account health
2. Platform compatibility
3. Content quality
4. Consistent but not spammy posting cadence
5. Safe stopping in cases where operator approval is required

Executor can only share jobs that are ready, secure, and have clear approval status.

```text
No safety clearance → No post
No approval when required → No post
No caption/assets → No post
Platform warning → Stop and escalate
```

## 2. Publishing Types

Supported publishing types:

- Feed post
- Story
- Reel
- Carousel
- Sharing produced from DM/request output

Each publishing type must be explicitly specified in JQP:

```json
"posting": {
  "surface": "feed | story | reel | carousel",
  "scheduled_for": null,
  "requires_human_approval": true,
  "approval_reason": "warmup_phase"
}
```

## 3. Warm-up Phase — First 14 Days

For new or low trust signal accounts, a controlled posting cadence is applied for the first 14 days.

### Feed Post

```text
Maximum: 1 feed post every 48 hours
Approximate: 3-4 posts per week
```

During the warm-up, all feed posts require Operator approval.

### Story

```text
Maximum: 1-2 stories per day
```

Can be auto-approved, but only in low-risk story types:

- WIP / drawing phase
- casual update
- simple content in good morning / good night style
- new post announcement

High-skin, teasing, L2 or commission related stories require Operator approval.

### Reel

```text
First week: no reel sharing
Second week: maximum 1 reel per week
```

All reel shares within the warm-up require Operator approval.

## 4. Publishing Hours

Since the target audience is the global commission audience, sharing hours are planned according to Turkey time but with global reach in mind.

### Main Publishing Window

```text
TRT 18:00 - 22:00
```

This window is the main window for the European evening and the beginning of the US East coast morning/afternoon.

### Night Operation

```text
TRT 02:00 - 04:00
```

This window is available for the US West Coast, but it is not an automatic sharing window.

### Night Approval Rule

```text
All public post/story/reel operations between TRT 00:00 and 06:00 require Operator approval.
```

Executor cannot perform public action without approval during the night period.

## 5. Pacing and Anti-Spam Rules

The purpose of this section is not to deceive the platform; it is to protect account health, user experience, and content quality.

### Minimum Intervals

- Minimum 48 hours between feed posts, minimum 24 hours after warm-up.
- Stories should be spread over the same day; should not be spammed repeatedly.
- Reel sharing should be kept sparse so as not to overwhelm the feed and story rhythm.

### Same Day Repeat

The following should not be repeated on the same day:

- same character + same outfit + same pose
- small variation of the same prompt structure
- crop/color variant of the same image
- same CTA/caption pattern

## 6. Diversity Rules

Visual diversity is sought for the rhythm of the feed and the perception of quality.

### Exposure Rotation

No two posts in a row should be from the same pose family.

Example pose families:

- close-up portrait
- full body standing
- back view
sitting pose
- action pose
- mirror/selfie framing
- low-angle dramatic shot

Rule:

```text
last_post.pose_family == next_post.pose_family → needs_review or choose next variant
```

### Color/Atmosphere Rotation

Contents on top of each other should not have the same visual atmosphere.

Example:

- If the previous post was dark/gritty, the next post may be more colorful or cleanly lit.
- If the previous post was neon/night, the next post may be daylight/studio/fantasy.
- The same dark atmosphere cannot be used three times in a row.

### Style / LoRA Rotation

Manager or Artist cannot use the same LoRA, model combination or prompt structure more than 3 times in a row.

```text
same_style_chain >= 3 → force style rotation or operator approval
```

The goal is to prevent the feed from looking monotonous.

## 7. Approval Matrix

### Warm-up Feed Post

Decision:

```text
requires_human_approval = true
```

For the first 14 days, each feed post requires Operator approval.

### Post-Warm-up Low-risk Feed

Terms:

- CSP L0 or low risk L1
- caption ready
- hashtag ready
- asset has passed quality control
- posting window convenient
- does not repeat with the last content

Decision:

```text
auto_approved olabilir
```

### Story — WIP / Casual

Terms:

- WIP, drawing phase, announcement or simple daily story
- CSP L0 or low risk L1
- no commission/price talk
- no risky visuals/captions

Decision:

```text
auto_approved olabilir
```

### Story — Teasing / High Skin

Terms:

- intense teasing
- high skin exposure
- L2 limit
- platform policy risk

Decision:

```text
requires_human_approval = true
```

### Reel

Each reel requires Operator approval within the warm-up.

After warm-up, the reel may be auto-approved, but Operator approval is preferred for the first few reels.

### DM Reply

Posting Protocol does not generate DM replies; However, it checks the approval status of responses linked to public action or commission.

- Simple greeting / requesting brief: can be auto.
- Price, payment, commission, delivery, rights/license, risky content: Operator approval required.

### CSP L2/L3

```text
L2_SPICY → operator approval required
L3_EXPLICIT → Instagram publish yasak
```

L3 content cannot enter the Instagram posting pipeline.

## 8. Caption / Hashtag Addiction

Posting Protocol does not generate captions or hashtags.

These are included in `CAPTION_HASHTAG_PROTOCOL.md`.

Before sharing, Executor checks:

```text
payload.text_content.caption exists
payload.text_content.hashtags exists or hashtags_not_required == true
caption safety passed
hashtag safety passed
```

If the caption or hashtag is missing, the post will not be posted.

## 9. Engagement Actions

Posting Protocol does not include automation of likes, follows, comments or random discover interactions.

Rule:

```text
Like / follow / comment / unsolicited DM actions are out of scope.
```

Such external interactions are handled only with Operator approval or under a separate Engagement Protocol.

Executor cannot perform engagement action automatically during the posting task.

## 10. Executor Pre-flight Checklist

Executor performs the following checks before public action:

```text
1. Is job.status appropriate?
2. Are payload.assets ready?
3. Are caption/hashtagtag ready?
4. Is CSP safety.can_publish == true?
5. Is approval.status appropriate?
6. Are warm-up / pacing limits respected?
7. Is the publishing time appropriate?
8. Is there pose/style/color repetition risk versus recent posts?
9. Is there a platform warning or action block?
10. Is the account in review/lockdown mode?
```

If one of these checks fails, the post will not be posted.

## 11. Circuit Breakers

Executor stops all public operations and calls Incident Protocol in the following cases.

### Login Challenge

Example:

```text
"Was this login attempt you?"
"Suspicious login attempt"
"Confirm your identity"
```

Decision:

```text
Stop all actions. Escalate to Operator.
```

### Action Block

Example:

```text
"We cannot perform this action right now"
"Action blocked"
"Try again later"
```

Decision:

```text
Stop all public actions. Enter review mode.
```

### Platform Policy Warning

If you receive a community guidelines, content removal, or account health warning:

```text
Stop posting. Trigger CSP Incident Response + Incident Protocol.
```

### Reach Anomaly

Low reach of a single post alone is not evidence of a shadowban.

Review signal:

```text
If the average of the last 3 posts drops 70-80% below baseline, review is required.
```

If low reach is accompanied by platform alerts, action blocks, or a sharp drop in follower engagement, the operation is stopped.

## 12. Scheduling Rules

A scheduled post can be created, but the following fields must be clear:

```json
"posting": {
  "surface": "feed",
  "scheduled_for": "2026-05-08T19:30:00+03:00",
  "timezone": "Europe/Istanbul",
  "window": "main_prime_time",
  "requires_human_approval": true
}
```

When the schedule time comes, Executor runs the pre-flight checklist again.

The old approval cannot bypass the new risk status.

## 13. Public Action Stop Rules

Executor does not take action in the following situations:

- approval pending
- CSP can_publish false
- L2 content uncertified
- L3 content
- caption/hashtagtag is missing
- missing assets or no quality control
- warm-up/pacing limit exceeded
- no confirmation in night window
- login challenge
action block
- platform warning
- account in review/lockdown mode

## 14. Final Rule

```text
When unsure, do not post. Ask Operator.
```

Publishing is riskier than producing. The Executor's default behavior is to stay safe, not to rush.
