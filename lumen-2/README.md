# Lumen 2 — Super Early Beta 1.0

Version `1.0.0-beta.1`. Experimental local project companion, memory workspace,
and NumPy inference runtime. This is an early source distribution, not a finished
conversational assistant or a verified general reasoning system.

## Included

- Local web UI, SQLite records, notes, tasks, and source registration.
- Braid 3-of-5 recovery and bounded context packets.
- Mirror Array visualization and inference implementations for the existing
  story, relational, dialogue, Mirrorfield and scaled experimental model formats.
- Self-contained runtime dependencies previously stored in sibling research folders.

**Model weights are not included.** The workspace opens without them, but chat
generation remains unavailable until compatible local checkpoints are installed.
Saved conversations, private documents, training corpora, experiment logs and
training/reproduction pipelines are also excluded. This is not a complete
training reproduction package. The original local installations are unchanged.

## Run the workspace

Requires Node.js 24 or newer. There are no npm dependencies to install.

```sh
cd lumen-2
npm test
npm start
```

Open `http://127.0.0.1:3220`. If your original Lumen 2 already occupies that port,
stop it normally or choose another port using `LUMEN2_PORT`:

```powershell
$env:LUMEN2_PORT = '3221'
npm start
```

On Windows, `START-LUMEN-2.cmd` invokes the save-and-reopen launcher. It refuses
to stop a process belonging to a different workspace. New records are created
under this folder's ignored `data/` directory. No personal sources are registered
automatically. Register a folder explicitly through the Library screen.

## Optional local inference

Python 3.10+ and NumPy are required only for inference:

```sh
python -m venv .venv
```

Windows:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

macOS/Linux:

```sh
.venv/bin/python -m pip install -r requirements.txt
```

The application finds this local virtual environment. Alternatively set
`LUMEN2_PYTHON` to the absolute path of your Python executable before starting.

If you already have a compatible Lumen 2 installation, copy its trusted
`research/checkpoints/manifest.json` and the checkpoint files referenced by that
manifest into the same relative directory here, **locally only**. The existing
runtime expects the Stage 11 `ecology` and `student` entries as its baseline;
optional entries enable additional modes. Do not invent a manifest or substitute
unrelated model weights. Checkpoint SHA-256 checks verify agreement with the
manifest, not the trustworthiness of an unknown publisher. No model is downloaded
automatically. The checkpoint directory is ignored by Git.

## Limits and research status

Names, entity recall, conversation continuity and coding remain unreliable.
Model-mode names and historical source comments describe experiments; they do not
establish that every checkpoint or performance claim has been independently
reproduced. Larger model modes may be listed even when their weights are absent.

Matched geometric encoding and decoding can reproduce direct weighted routing;
this alone is not evidence of a language advantage. Recruitment weights do not
necessarily skip computation. Mirror labels are design conventions, not evidence
of subjective experience. Braid fragments on one disk do not protect against
loss of that disk and are not encryption.

## Verification and provenance

`npm test` exercises a fresh workspace without weights, local-origin/CSRF checks,
note persistence across restart, and every three-of-five fragment combination.
`python -B research/check_runtime.py` checks all bundled inference imports without
opening checkpoints. These are packaging checks, not model-quality evaluations.

`SOURCE_SNAPSHOT.json` records hashes of the selected original files before
portability edits. Runtime paths, default Python discovery, automatic personal
source registration and the release label were adjusted for this distribution.
No new license grant is introduced by this snapshot.
