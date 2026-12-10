# Native Reviewer Guidelines — TFAI v1

## Purpose

Independently assess the original text and intended task for each pilot record. AI-review results are background evidence only; they must not influence a reviewer into approving content they would otherwise reject.

## Who may review

Use a native speaker or a demonstrably qualified language professional for the language being assessed. For code-switching, the reviewer must be competent in both Kiswahili and English. Record the reviewer's real name or approved reviewer identifier and a brief, verifiable qualification. Do not publish private contact details.

## Required checks

- **Meaning:** the source and response preserve the intended meaning; no unsupported facts are introduced.
- **Naturalness:** wording sounds natural to fluent speakers in the stated language.
- **Grammar and spelling:** spelling, morphology, agreement, punctuation, and sentence structure are acceptable.
- **Task-specific quality:** conversation coherence, answer correctness, translation fidelity, or appropriate code-switching.
- **Context:** no misleading cultural assumptions, offensive phrasing, or context loss.

Review the actual source record, not just this template or its ID. If the original queue text is unavailable, do not attest.

## Allowed decisions

- `approved`: all required checks pass; suitable for the intended task.
- `needs_revision`: fixable language or quality issues remain.
- `rejected`: materially incorrect, unsafe, misleading, or unsuitable.

Use `null` for a check only when the review has not been performed. Do not use a blank or null value to imply approval.

## Attestation requirements

For each completed review, provide:
- record ID matching the original queue;
- real reviewer identity/identifier and qualification;
- ISO-8601 timestamp with timezone;
- explicit decision and per-check outcomes;
- concise notes explaining issues or approval rationale;
- a unique attestation ID and the SHA-256 of the exact source record reviewed.

The reviewer must submit or confirm their own attestation. No agent, script, AI model, or project maintainer may fabricate reviewer identity, approval, timestamp, or signature.

## Workflow

1. Verify the original queue and its SHA-256.
2. Give each reviewer the exact original record and its matching template.
3. Keep each reviewer decision independent.
4. Append completed attestations; never overwrite the source queue.
5. Re-run the project's strict native-review validator and inspect every rejection.
6. Keep importer and SFT blocked until the existing release gates accept the evidence.

This package does not authorize importing, training, checkpoint replacement, merging, or deployment.
