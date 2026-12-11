# Public beta chat weights

Two small, experimental Stage 11 models are bundled: ecology (260,310 parameters)
and its distilled student (260,843 parameters). Default chat uses ecology.
No cloud account, API key or GPU is required. Python and NumPy run inference locally.

The inspected training source initializes these models from scratch and uses
20,000 public TinyStories plus generated relational and dialogue exercises.
The student is distilled from that ecology. These are earlier models than the
private-document-trained Stage 13–17 research variants; those are not distributed.

Checks before publication: original Stage 11 source pins match; tokenizer rebuilt
exactly from the pinned story corpus; cached tokens decode exactly to that corpus;
the selected run's recorded training stream hash was reproduced; checkpoint hashes
match the original report. NPZ files load without pickle and contain model arrays
and architecture identifiers, not conversation logs. See `provenance.json`.

This is provenance checking, not a new training reproduction or a guarantee against
all extraction attacks. Public training text may be memorized. No private
conversations or local Lumaria documents occur in the inspected training path.
Training files and personal saved records are not bundled. New users start with
an empty local database; their messages stay in their own ignored `data/` folder.

Expect narrow greetings and short responses; unfamiliar questions, names, coding,
facts and multi-turn conversation remain unreliable. Successful greeting tests
do not establish broad conversational competence. Do not treat replies as advice.

Source attribution: TinyStories, Ronen Eldan and Yuanzhi Li, synthetic fiction
generated with GPT-3.5 and GPT-4; revision
`f54c09fd23315a6f9c86f9dc80f725de7d8f9c64`.
Dataset: https://huggingface.co/datasets/roneneldan/TinyStories
Dataset terms: https://cdla.dev/sharing-1-0/ (CDLA-Sharing-1.0).
No raw dataset is redistributed here. This note does not grant a new license
to the repository's original code or weights.
