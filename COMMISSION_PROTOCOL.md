# Protocol #12 — Commission Protocol

Commission Protocol is the protocol that will manage paid work, pricing, payment, revision, delivery and licensing processes after the Instagram Studio account grows.

Status: **v0.1 — deferred / pending for growth phase**

## 1. Current Decision

This protocol will not be detailed for now.

Reason:

```text
The account is in an early growth phase. Commission requests are not the expected primary flow.
```

For now, the purpose of the system is:

- establish account rhythm
- producing free/request-based content
- Establishing a secure posting pipeline
- Testing the DM/request triage system
- Strengthening Artist/Dispatcher/Approval flows

## 2. Commission Signal Behavior

If a user asks for price, payment, special order or paid job, Manager classifies it as `COMMISSION_SIGNAL`.

Example signals:

```text
How much?
Do you take commissions?
Can I pay for a custom one?
What are your prices?
I want to order a character.
```

Rule:

```text
Commission signal → pending_operator
```

Manager, Dispatcher or Executor does not itself promise prices, payment methods, delivery times, licenses or commercial use.

## 3. Auto Reply Limit

The simple and low-risk availability answer may be auto in the future; However, during v0.1, commission conversations require Operator approval.

Default response behavior:

```text
Do not quote price.
Do not promise delivery.
Do not accept payment.
Ask Operator.
```

## 4. Operator Gate

The following topics always require operator approval:

- price
- payment method
- package
- delivery date
- right to revision
- commercial use
- license
- refund/cancellation
- customer dispute
- special request limits

## 5. Future Expansion

When the account grows, this protocol will be expanded with the following titles:

- packages
- pricing
- sample brief form
- production flow after payment
- right to revision
- delivery formats
- license/usage language
- refund/cancellation approach
- customer communication templates
- commission queue

## 6. Final Rule

```text
Until Commission Protocol is fully defined, all paid-work signals stop at Operator Gate.
```
