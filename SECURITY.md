# Security and privacy

## Supported scope

`lecture-transcriber` is a local research/study utility, run with the current user's permissions. It has no server, telemetry, analytics, or cloud transcription integration. `main` is the only maintained branch once released; older snapshots are unsupported.

## Reporting

Please do not open a public Issue containing real recordings, transcripts, credentials, personal data, or exploit details. Use GitHub's private vulnerability reporting / Security advisories for this repository to report a vulnerability. Include affected file/function, minimal reproduction using synthetic fixtures, impact, and suggested mitigation. If private reporting is unavailable, open a minimal non-sensitive Issue asking the maintainer to enable a private channel.

## Threat model and practical guidance

- **Audio is sensitive.** Outputs include raw machine transcripts and timestamps; handle `out/`, `_work/`, logs, and checkpoints as confidential as the source recording. Keep them out of Git and shared cloud drives unless authorized.
- **Models are not included.** Only use weights from official upstream sources after checking model cards and hashes. The Paraformer path loads a legacy PyTorch pickle; it sets `TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD=1` only because trusted official weights require it. Never load untrusted `.pt`, `.bin`, `.pkl`, or custom code. Do not remove that warning when adding new model loaders.
- **Dependencies** execute locally with your permissions. Review/update for advisories as needed; dependency vulnerability reports may be out of this repository's control if the issue is solely upstream.
- **Prompt templates** are not instructions to an Agent to exfiltrate data; they only bias ASR vocabulary. Be careful when feeding arbitrary transcripts into downstream LLM tools: transcripts can contain prompt-injection text spoken in the recording, so treat them as untrusted data.
- **No accuracy guarantee.** ASR errors can change names, numbers, medical/legal meaning, or formulas. Do not use raw transcripts as sole authority for safety-critical decisions; human review is required.
