"""Bounded Zero-PyTorch Pure-NumPy Inference for Lumen 2 (`research/infer_lumen2.py`).

Modes:
  - `mirror_ecology`: Stage 12/13 Coherence + 7-Shell Mirror Array Ecology (`NumpyCoherenceMirrorServer`,
    supporting live test-time `hopfieldSteps` and `akornSteps` scaling with `0` extra weights!).
  - `ecology` / `backbone_only` / `relational_only` / `dialogue_only`: Stage 11A Organ Ecology.
  - `student`: Stage 11B Distilled Student.

Verifies SHA-256 checkpoint integrity against `checkpoints/manifest.json` on every single call.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
from pathlib import Path
import sys
import time
import unicodedata
import numpy as np

HERE = Path(__file__).resolve().parent
SCALE_LAB_DIR = HERE / "scale_lab"
MIRRORFIELD_LAB_DIR = HERE / "mirrorfield_lab"
COHERENCE_LAB_DIR = HERE / "coherence_lab"
STAGE11_DIR = HERE / "runtime"
STAGE10_DIR = HERE / "runtime"
sys.path[:0] = [str(SCALE_LAB_DIR), str(MIRRORFIELD_LAB_DIR), str(COHERENCE_LAB_DIR), str(STAGE11_DIR), str(STAGE10_DIR)]

from coherence_numpy import NumpyCoherenceMirrorServer
from mirror_canon import realign_orbits_to_resonance_gravity
from mirrorfield_cdma import VALID_ALIGNMENT_MODES
from mirrorfield_numpy import NumpyMirrorfieldServer
from scale_numpy import NumpyScaledMirrorfieldServer, VALID_SCALE_ALIGNMENTS
from stage11_ecology_numpy import EOT_TOKEN_ID, NumpyOrganEcologyServer
from stage10_numpy import NumpyStage10Server

MAX_INPUT_BYTES = 3072
MAX_OUTPUT_BYTES = 320
MAX_CHECKPOINT_BYTES = 64 * 1024 * 1024
VALID_MODES = (
    "scale_5p2m_h8",
    "scale_1p7m_h8",
    "mirrorfield_cdma",
    "mirror_ecology",
    "ecology",
    "student",
    "backbone_only",
    "relational_only",
    "dialogue_only",
)
ALL_VALID_ALIGNMENTS = ("aligned", "swapped_codes", "swapped_roles", "swapped_clauses", "unaligned_perm")
UNUSED_CTRL_BYTES = np.array([i for i in range(32) if i not in (9, 10, 30)], dtype=np.int64)


def display_text(raw: bytes) -> str:
    return "".join(
        c for c in raw.decode("utf8", errors="replace")
        if c in "\n\t" or unicodedata.category(c) not in ("Cc", "Cf", "Cs")
    )


def infer(manifest_path: Path, request: dict) -> dict:
    context = request.get("context")
    count = request.get("count", MAX_OUTPUT_BYTES)
    seed = request.get("seed", 1)
    temperature = request.get("temperature", 0.45)
    mode = request.get("mode", "ecology")
    hopfield_override = request.get("hopfieldSteps")
    akorn_override = request.get("akornSteps")
    alignment_mode = request.get("alignmentMode", "aligned")

    if not isinstance(context, str) or not 1 <= len(context.encode("utf8")) <= MAX_INPUT_BYTES:
        raise ValueError("Use 1–3072 UTF-8 input bytes.")
    if type(count) is not int or not 1 <= count <= MAX_OUTPUT_BYTES:
        raise ValueError("Use 1–320 output bytes.")
    if type(seed) is not int or not 0 <= seed <= 4294967295:
        raise ValueError("Use an unsigned 32-bit sample seed.")
    if type(temperature) not in (float, int) or not 0.15 <= temperature <= 1.5:
        raise ValueError("Temperature must be between 0.15 and 1.5.")
    if mode not in VALID_MODES:
        raise ValueError("Unsupported ecology mode.")
    if hopfield_override is not None and (type(hopfield_override) is not int or not 0 <= hopfield_override <= 8):
        raise ValueError("hopfieldSteps must be an integer between 0 and 8.")
    if akorn_override is not None and (type(akorn_override) is not int or not 1 <= akorn_override <= 8):
        raise ValueError("akornSteps must be an integer between 1 and 8.")
    if alignment_mode not in ALL_VALID_ALIGNMENTS:
        raise ValueError("Unsupported alignmentMode.")

    manifest = json.loads(Path(manifest_path).read_text(encoding="utf8"))
    if mode == "student":
        ckpt_entry = manifest["student"]
    elif mode == "scale_5p2m_h8":
        if "scale5p2m" not in manifest:
            raise ValueError("The Stage 15 4.8M Scaled Epistemic H_8 checkpoint is not installed yet.")
        ckpt_entry = manifest["scale5p2m"]
    elif mode == "scale_1p7m_h8":
        if "scale1p7m" not in manifest:
            raise ValueError("The Stage 15 1.7M Scaled Epistemic H_8 checkpoint is not installed yet.")
        ckpt_entry = manifest["scale1p7m"]
    elif mode == "mirrorfield_cdma":
        if "mirrorfieldCdma" not in manifest:
            raise ValueError("The Stage 14 Mirrorfield CDMA checkpoint is not installed yet.")
        ckpt_entry = manifest["mirrorfieldCdma"]
    elif mode == "mirror_ecology":
        if "mirrorEcology" not in manifest:
            raise ValueError("The Stage 12/13 Coherence + Mirror Array checkpoint is not installed yet.")
        ckpt_entry = manifest["mirrorEcology"]
    else:
        ckpt_entry = manifest["ecology"]
    ckpt_path = (manifest_path.parent / ckpt_entry["filename"]).resolve()
    expected_sha = ckpt_entry["sha256"]

    with ckpt_path.open("rb") as stream:
        snapshot = stream.read(MAX_CHECKPOINT_BYTES + 1)
    if len(snapshot) > MAX_CHECKPOINT_BYTES:
        raise ValueError("Checkpoint exceeds the local inference limit.")
    digest = hashlib.sha256(snapshot).hexdigest()
    if digest != expected_sha:
        raise ValueError("Saved checkpoint SHA-256 does not match verified manifest.")

    encoded = context.encode("utf8")
    rng = np.random.default_rng(seed)
    t_start = time.perf_counter()

    gr_hist, gc_hist, ptr_hist, conf_hist, kr_hist, neff_hist = [], [], [], [], [], []
    pfold_hist = []
    res_hist, mirror_hist = [], []
    last_rings = None
    eff_hopfield = 0
    eff_akorn = 0
    eff_hadamard = False
    eff_arm = None
    eff_align = None
    raw = bytearray()
    stopped_on_eot = False
    tok_count = 0

    with np.load(io.BytesIO(snapshot), allow_pickle=False) as z:
        arrays = {k: z[k].copy() for k in z.files}

    if mode == "student":
        srv = NumpyStage10Server(arrays, dtype=np.float64)
        st = srv.init_state(1)
        for tid in srv.tokenizer.encode(context):
            st, lg = srv.step(st, np.array([tid], dtype=np.int64))
        for _ in range(128):
            scaled = lg[0].copy() / float(temperature)
            scaled[UNUSED_CTRL_BYTES] = -1e9
            probs = np.exp(scaled - np.max(scaled))
            probs /= np.sum(probs)
            tid = int(rng.choice(len(probs), p=probs))
            if tid == EOT_TOKEN_ID:
                stopped_on_eot = True
                break
            chunk = srv.tokenizer.token_bytes[tid]
            if len(raw) + len(chunk) > count:
                raw.extend(chunk[: count - len(raw)])
                break
            raw.extend(chunk)
            tok_count += 1
            if len(raw) >= count:
                break
            st, lg = srv.step(st, np.array([tid], dtype=np.int64))
        format_version = "lumen2-stage11b-student-v1"
    elif mode in ("scale_5p2m_h8", "scale_1p7m_h8"):
        eff_align_req = "swapped_roles" if alignment_mode == "swapped_codes" else alignment_mode
        if eff_align_req not in VALID_SCALE_ALIGNMENTS:
            eff_align_req = "aligned"
        srv = NumpyScaledMirrorfieldServer(arrays, dtype=np.float64)
        st = srv.init_state(1)
        prompt_str = context if context.startswith("\n") else ("\n" + context)
        for tid in srv.tokenizer.encode(prompt_str):
            st, lg, tel = srv.step(
                st,
                np.array([tid], dtype=np.int64),
                mode="ecology",
                hopfield_steps_override=hopfield_override,
                alignment_mode=eff_align_req,
            )
        gen_tids = []
        for _ in range(96):
            gr_hist.append(float(tel["g_r"][0]))
            gc_hist.append(float(tel["g_c"][0]))
            ptr_hist.append(float(tel["ptr_mass"][0]))
            conf_hist.append(float(tel["conflict"][0]))
            neff_hist.append(float(tel["n_eff"][0]))
            pfold_hist.append([float(x) for x in tel["p_fold"][0]])
            res_hist.append(tel["resonanceState"])
            mirror_hist.append(int(tel["activeMirrorId"]))
            last_rings = tel["mirrorRings"]
            eff_hopfield = int(tel.get("hopfieldSteps", 0))
            eff_arm = str(tel.get("mirrorfieldArm", mode))
            eff_align = str(tel.get("alignmentMode", eff_align_req))
            adj_lg = lg[0].copy()
            if len(gen_tids) >= 4:
                for pt in set(gen_tids[-8:]):
                    if pt != EOT_TOKEN_ID:
                        adj_lg[pt] -= 0.30
            scaled = adj_lg / float(temperature)
            scaled[UNUSED_CTRL_BYTES] = -1e9
            probs = np.exp(scaled - np.max(scaled))
            probs /= np.sum(probs)
            tid = int(rng.choice(len(probs), p=probs))
            if tid == EOT_TOKEN_ID:
                stopped_on_eot = True
                break
            chunk = srv.tokenizer.token_bytes[tid]
            if len(raw) + len(chunk) > count:
                raw.extend(chunk[: count - len(raw)])
                break
            raw.extend(chunk)
            gen_tids.append(tid)
            tok_count += 1
            if len(raw) >= count:
                break
            st, lg, tel = srv.step(
                st,
                np.array([tid], dtype=np.int64),
                mode="ecology",
                hopfield_steps_override=hopfield_override,
                alignment_mode=eff_align_req,
            )
        format_version = f"lumen2-stage15-{mode}-v1"
    elif mode == "mirrorfield_cdma":
        mf_align = "swapped_codes" if alignment_mode in ("swapped_roles", "swapped_clauses") else alignment_mode
        if mf_align not in VALID_ALIGNMENT_MODES:
            mf_align = "aligned"
        srv = NumpyMirrorfieldServer(arrays, dtype=np.float64)
        st = srv.init_state(1)
        for tid in srv.tokenizer.encode(context):
            st, lg, tel = srv.step(
                st,
                np.array([tid], dtype=np.int64),
                mode="ecology",
                hopfield_steps_override=hopfield_override,
                alignment_mode=mf_align,
            )
        for _ in range(128):
            gr_hist.append(float(tel["g_r"][0]))
            gc_hist.append(float(tel["g_c"][0]))
            ptr_hist.append(float(tel["ptr_mass"][0]))
            conf_hist.append(float(tel["conflict"][0]))
            neff_hist.append(float(tel["n_eff"][0]))
            pfold_hist.append([float(x) for x in tel["p_fold"][0]])
            res_hist.append(tel["resonanceState"])
            mirror_hist.append(int(tel["activeMirrorId"]))
            last_rings = tel["mirrorRings"]
            eff_hopfield = int(tel.get("hopfieldSteps", 0))
            eff_arm = str(tel.get("mirrorfieldArm", "cdma_fold"))
            eff_align = str(tel.get("alignmentMode", mf_align))
            scaled = lg[0].copy() / float(temperature)
            scaled[UNUSED_CTRL_BYTES] = -1e9
            probs = np.exp(scaled - np.max(scaled))
            probs /= np.sum(probs)
            tid = int(rng.choice(len(probs), p=probs))
            if tid == EOT_TOKEN_ID:
                stopped_on_eot = True
                break
            chunk = srv.tokenizer.token_bytes[tid]
            if len(raw) + len(chunk) > count:
                raw.extend(chunk[: count - len(raw)])
                break
            raw.extend(chunk)
            tok_count += 1
            if len(raw) >= count:
                break
            st, lg, tel = srv.step(
                st,
                np.array([tid], dtype=np.int64),
                mode="ecology",
                hopfield_steps_override=hopfield_override,
                alignment_mode=mf_align,
            )
        format_version = "lumen2-stage14-mirrorfield-cdma-v1"
    elif mode == "mirror_ecology":
        srv = NumpyCoherenceMirrorServer(arrays, dtype=np.float64)
        st = srv.init_state(1)
        for tid in srv.tokenizer.encode(context):
            st, lg, tel = srv.step(
                st,
                np.array([tid], dtype=np.int64),
                mode="ecology",
                hopfield_steps_override=hopfield_override,
                akorn_steps_override=akorn_override,
            )
        for _ in range(128):
            gr_hist.append(float(tel["g_r"][0]))
            gc_hist.append(float(tel["g_c"][0]))
            ptr_hist.append(float(tel["ptr_mass"][0]))
            conf_hist.append(float(tel["conflict"][0]))
            kr_hist.append(float(tel["kuramoto_r"][0]))
            res_hist.append(tel["resonanceState"])
            mirror_hist.append(int(tel["activeMirrorId"]))
            last_rings = tel["mirrorRings"]
            eff_hopfield = int(tel.get("hopfieldSteps", 0))
            eff_akorn = int(tel.get("akornSteps", 0))
            eff_hadamard = bool(tel.get("dualHadamard", False))
            scaled = lg[0].copy() / float(temperature)
            scaled[UNUSED_CTRL_BYTES] = -1e9
            probs = np.exp(scaled - np.max(scaled))
            probs /= np.sum(probs)
            tid = int(rng.choice(len(probs), p=probs))
            if tid == EOT_TOKEN_ID:
                stopped_on_eot = True
                break
            chunk = srv.tokenizer.token_bytes[tid]
            if len(raw) + len(chunk) > count:
                raw.extend(chunk[: count - len(raw)])
                break
            raw.extend(chunk)
            tok_count += 1
            if len(raw) >= count:
                break
            st, lg, tel = srv.step(
                st,
                np.array([tid], dtype=np.int64),
                mode="ecology",
                hopfield_steps_override=hopfield_override,
                akorn_steps_override=akorn_override,
            )
        format_version = "lumen2-stage13-coherence-mirror-v1"
    else:
        srv = NumpyOrganEcologyServer(arrays, dtype=np.float64)
        st = srv.init_state(1)
        for tid in srv.tokenizer.encode(context):
            st, lg, tel = srv.step(st, np.array([tid], dtype=np.int64), mode=mode)
        for _ in range(128):
            gr_hist.append(float(tel["g_r"][0]))
            gc_hist.append(float(tel["g_c"][0]))
            ptr_hist.append(float(tel["ptr_mass"][0]))
            conf_hist.append(float(tel["conflict"][0]))
            scaled = lg[0].copy() / float(temperature)
            scaled[UNUSED_CTRL_BYTES] = -1e9
            probs = np.exp(scaled - np.max(scaled))
            probs /= np.sum(probs)
            tid = int(rng.choice(len(probs), p=probs))
            if tid == EOT_TOKEN_ID:
                stopped_on_eot = True
                break
            chunk = srv.tokenizer.token_bytes[tid]
            if len(raw) + len(chunk) > count:
                raw.extend(chunk[: count - len(raw)])
                break
            raw.extend(chunk)
            tok_count += 1
            if len(raw) >= count:
                break
            st, lg, tel = srv.step(st, np.array([tid], dtype=np.int64), mode=mode)
        format_version = "lumen2-stage11a-ecology-v1"
    step_num = int(ckpt_entry.get("step", 2000))

    elapsed_ms = (time.perf_counter() - t_start) * 1000.0
    raw_bytes = bytes(raw)
    telemetry = dict(
        meanGr=float(np.mean(gr_hist)) if gr_hist else 0.0,
        maxGr=float(np.max(gr_hist)) if gr_hist else 0.0,
        meanGc=float(np.mean(gc_hist)) if gc_hist else 0.0,
        maxGc=float(np.max(gc_hist)) if gc_hist else 0.0,
        maxPtrMass=float(np.max(ptr_hist)) if ptr_hist else 0.0,
        maxConflict=float(np.max(conf_hist)) if conf_hist else 0.0,
        stoppedOnEot=stopped_on_eot,
        tokensGenerated=tok_count,
        totalMs=round(elapsed_ms, 2),
        msPerToken=round(elapsed_ms / max(tok_count, 1), 3),
    )
    if res_hist:
        counts = {s: res_hist.count(s) for s in ("calm", "stressed", "witness")}
        dominant = max(counts, key=counts.get)
        dom_mirrors = [m for m, s in zip(mirror_hist, res_hist) if s == dominant]
        active = max(set(dom_mirrors), key=dom_mirrors.count) if dom_mirrors else 6
        rings = realign_orbits_to_resonance_gravity(dominant, active_mirror_id=active)
        telemetry.update(
            resonanceState=dominant,
            activeMirrorId=int(active),
            mirrorRings={str(k): int(v) for k, v in rings.items()},
            finalMirrorRings={str(k): int(v) for k, v in (last_rings or rings).items()},
            resonanceCounts=counts,
            meanKuramotoOrderR=float(np.mean(kr_hist)) if kr_hist else 0.0,
            hopfieldSteps=eff_hopfield,
            akornSteps=eff_akorn,
            dualHadamard=eff_hadamard,
            **(dict(
                mirrorfieldArm=eff_arm,
                alignmentMode=eff_align,
                meanNeff=round(float(np.mean(neff_hist)), 3) if neff_hist else 1.0,
                onsetPocketShares=[round(x, 3) for x in pfold_hist[0]] if pfold_hist else [0.25, 0.25, 0.25, 0.25],
            ) if eff_arm is not None else {}),
        )

    return dict(
        engine="lumen2-ecology",
        ecologyMode=mode,
        experimental=True,
        text=display_text(raw_bytes),
        rawBase64=base64.b64encode(raw_bytes).decode("ascii"),
        checkpointSha256=digest,
        step=step_num,
        inputSha256=hashlib.sha256(encoded).hexdigest(),
        inputBytes=len(encoded),
        outputBytes=len(raw_bytes),
        seed=seed,
        temperature=temperature,
        formatVersion=format_version,
        telemetry=telemetry,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True)
    args = parser.parse_args()
    try:
        request_bytes = sys.stdin.buffer.read(16385)
        if len(request_bytes) > 16384:
            raise ValueError("Inference request is too large.")
        request = json.loads(request_bytes.decode("utf8"))
        if not isinstance(request, dict):
            raise ValueError("Inference request must be an object.")
        result = infer(Path(args.manifest), request)
        sys.stdout.buffer.write(json.dumps(result, ensure_ascii=True).encode("utf8"))
    except Exception as error:
        sys.stderr.write(f"Local Lumen 2 inference failed ({type(error).__name__}: {error}).\n")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
