"""Mirrorfield Coherent Folding v0.1 — Spread-Spectrum Neural CDMA Primitives
(`lumen-2/research/mirrorfield_lab/mirrorfield_cdma.py`).

Implements:
  1. Zero-parameter orthogonal `{-1, +1}` Walsh-Hadamard spreading codes (`HADAMARD_4`)
     and matched-amplitude uncoded baselines (`UNCODED_WRITE_4`, `UNCODED_READ_4`).
  2. Deterministic Golden-Ratio (`phi^-1`) quasiperiodic spatial field permutation
     (`perm_phi`, `inv_perm_phi` on `4 * 48 = 192` field coordinates) so the shared
     Mirrorfield bus is spatially non-periodic yet 100% invertible when aligned.
  3. Periodic vs. Quasiperiodic Heterogeneous 4-Pocket Temporal Gate Schedules (`D = 128`).
  4. Zero-training evaluation misalignment modes (`"aligned"`, `"swapped_codes"`,
     `"unaligned_perm"`) to falsify "fake diversity" on saved `.npz` checkpoints.

Epistemic boundary: Spread-spectrum coding provides internal multi-specialist interference
resistance and selective coherent decodability—NOT cryptographic confidentiality.
"""
from __future__ import annotations

import math
from typing import TYPE_CHECKING, Dict, Tuple
import numpy as np

if TYPE_CHECKING:
    import torch

PHI_INV = (math.sqrt(5.0) - 1.0) / 2.0  # 0.6180339887498949
VALID_ARMS = ("periodic", "heterogeneous", "cdma_fold")
VALID_ALIGNMENT_MODES = ("aligned", "swapped_codes", "unaligned_perm")

# Exact 4x4 Sylvester-Walsh-Hadamard matrix: (1/4) H_4 @ H_4.T == I_4
HADAMARD_4_NP = np.array(
    [
        [+1.0, +1.0, +1.0, +1.0],
        [+1.0, -1.0, +1.0, -1.0],
        [+1.0, +1.0, -1.0, -1.0],
        [+1.0, -1.0, -1.0, +1.0],
    ],
    dtype=np.float32,
)

# Role-swapped readout matrix (Forward [0,1] <-> Inverse [2,3]) for 0-training diagnostic
SWAPPED_READ_4_NP = HADAMARD_4_NP[[2, 3, 0, 1], :].copy()

# Uncoded shared-bus baseline matched for exact uniform-recruitment amplitude parity:
# At w_fold = [0.5, 0.5, 0.5, 0.5] (sum=2.0), c_ref = [2, 2, 2, 2], chips = 0.25 * sum_r u_r,
# so 0.25 * sum_{m=0..3} (2.0 * 0.25 * sum_r u_r) == 0.5 * (u_0 + u_1 + u_2 + u_3), matching CDMA!
UNCODED_WRITE_4_NP = np.full((4, 4), 0.25, dtype=np.float32)
UNCODED_READ_4_NP = np.ones((4, 4), dtype=np.float32)


def build_golden_permutation(dim: int = 192) -> Tuple[np.ndarray, np.ndarray]:
    """Deterministic non-periodic quasiperiodic coordinate permutation via Weyl sequence `{k * phi^-1}`."""
    keys = [(((i + 1) * PHI_INV) % 1.0, i) for i in range(dim)]
    keys.sort(key=lambda item: item[0])
    perm = np.array([idx for _, idx in keys], dtype=np.int64)
    inv_perm = np.empty_like(perm)
    inv_perm[perm] = np.arange(dim, dtype=np.int64)
    return perm, inv_perm


PERM_192_NP, INV_PERM_192_NP = build_golden_permutation(192)
IDENTITY_192_NP = np.arange(192, dtype=np.int64)


def build_pocket_schedules_np(nodes: int = 128, heterogeneous: bool = True) -> Dict[str, np.ndarray]:
    """Builds 4 local lattice pocket schedules (`4 x 32 = 128` channels, `0` extra learned parameters).

    - `heterogeneous=False` (Arm 1 Periodic Control):
      Identical 32-channel bias ramp tiled periodically 4x; uniform 20% bleed across `.` (`delim_drop = 0.80`).
    - `heterogeneous=True` (Arms 2 & 3 Non-Periodic Quasiperiodic Field):
      * Pocket 0 (`0..31`, Fast Syntax/Cue): `center = +0.75`, `delim_drop = 1.00` (zero-bleed reset at `.`)
      * Pocket 1 (`32..63`, Medium Phrase): `center = -0.55`, `delim_drop = 1.00` (zero-bleed reset at `.`)
      * Pocket 2 (`64..95`, Slow Clause Entity): `center = -1.85`, `delim_drop = 1.00` (zero-bleed reset at `.`)
      * Pocket 3 (`96..127`, Cross-Clause Rhythm): `center = -1.15`, `delim_drop = 0.88` (12% cross-clause rhythm)
      Each channel carries a non-periodic Golden-Ratio offset `0.25 * sin(2 * pi * k * phi^-1)`.
    """
    assert nodes == 128, "Mirrorfield v0.1 uses 4 pockets x 32 channels = 128 nodes."
    p_dim = 32
    if not heterogeneous:
        base_ramp = np.linspace(-1.60, -0.20, p_dim, dtype=np.float32)
        bz_init = np.tile(base_ramp, 4)
        delim_drop = np.full((nodes,), 0.80, dtype=np.float32)
    else:
        centers = (+0.75, -0.55, -1.85, -1.15)
        drops = (1.00, 1.00, 1.00, 0.88)
        bz_parts = []
        drop_parts = []
        for p_idx, (c_val, d_val) in enumerate(zip(centers, drops)):
            ks = np.arange(p_idx * p_dim + 1, (p_idx + 1) * p_dim + 1, dtype=np.float64)
            quasi = 0.25 * np.sin(2.0 * math.pi * ks * PHI_INV)
            local_slope = np.linspace(-0.25, 0.25, p_dim, dtype=np.float64)
            bz_parts.append((c_val + local_slope + quasi).astype(np.float32))
            drop_parts.append(np.full((p_dim,), d_val, dtype=np.float32))
        bz_init = np.concatenate(bz_parts, axis=0)
        delim_drop = np.concatenate(drop_parts, axis=0)
    return dict(bz_init=bz_init, delim_drop=delim_drop)


def cdma_spread_and_fold_torch(
    u_pockets: "torch.Tensor",
    w_fold: "torch.Tensor",
    use_cdma: bool,
    alignment_mode: str = "aligned",
) -> Tuple["torch.Tensor", "torch.Tensor", "torch.Tensor"]:
    """Writes 4 pocket packets `u_pockets` `(..., 4, 48)` onto one shared `192-D` Mirrorfield bus
    and folds them back to `(..., 48)` using recruitment weights `w_fold` `(..., 4)` (`sum = 2.0`).

    Returns `(y_fold, gamma_eff, field_bus)`:
      - `y_fold`: `(..., 48)` decoded orthographic packet (transient coherent readout).
      - `gamma_eff`: `(..., 4)` effective correlation gain per source pocket `<c_ref, c_write_r> / 4`.
      - `field_bus`: `(..., 192)` raw shared Mirrorfield vector before despreading.
    """
    import torch
    if alignment_mode not in VALID_ALIGNMENT_MODES:
        raise ValueError(f"Unsupported alignment_mode: {alignment_mode}")
    orig_shape = u_pockets.shape[:-2]
    dtype = u_pockets.dtype
    device = u_pockets.device

    if not use_cdma:
        c_w = torch.tensor(UNCODED_WRITE_4_NP, dtype=dtype, device=device)
        c_r = torch.tensor(UNCODED_READ_4_NP, dtype=dtype, device=device)
        # Write onto 4x48 = 192 shared bus: chips[m, d] = sum_r c_w[r, m] * u[r, d]
        chips = torch.einsum("rm,...rd->...md", c_w, u_pockets)
        field_bus = chips.reshape(*orig_shape, 192)
        c_ref = torch.einsum("...r,rm->...m", w_fold, c_r)
        y_fold = 0.25 * torch.einsum("...m,...md->...d", c_ref, chips)
        gamma_eff = 0.25 * torch.einsum("...m,rm->...r", c_ref, c_w)
        return y_fold, gamma_eff, field_bus

    c_w = torch.tensor(HADAMARD_4_NP, dtype=dtype, device=device)
    perm = torch.tensor(PERM_192_NP, dtype=torch.long, device=device)
    chips_write = torch.einsum("rm,...rd->...md", c_w, u_pockets)
    flat_write = chips_write.reshape(*orig_shape, 192)
    field_bus = flat_write.index_select(-1, perm)

    if alignment_mode == "aligned":
        c_r = c_w
        inv_p = torch.tensor(INV_PERM_192_NP, dtype=torch.long, device=device)
    elif alignment_mode == "swapped_codes":
        c_r = torch.tensor(SWAPPED_READ_4_NP, dtype=dtype, device=device)
        inv_p = torch.tensor(INV_PERM_192_NP, dtype=torch.long, device=device)
    else:  # "unaligned_perm"
        c_r = c_w
        inv_p = torch.tensor(IDENTITY_192_NP, dtype=torch.long, device=device)

    chips_read = field_bus.index_select(-1, inv_p).reshape(*orig_shape, 4, 48)
    c_ref = torch.einsum("...r,rm->...m", w_fold, c_r)
    y_fold = 0.25 * torch.einsum("...m,...md->...d", c_ref, chips_read)
    if alignment_mode == "unaligned_perm":
        # Under unaligned spatial permutation, coherent chip correlation collapses toward zero
        gamma_eff = torch.zeros_like(w_fold)
    else:
        gamma_eff = torch.clamp(0.25 * torch.einsum("...m,rm->...r", c_ref, c_w), min=0.0)
    return y_fold, gamma_eff, field_bus


def cdma_spread_and_fold_numpy(
    u_pockets: np.ndarray,
    w_fold: np.ndarray,
    use_cdma: bool,
    alignment_mode: str = "aligned",
    dtype=np.float64,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Pure-NumPy `float64` exact counterpart of `cdma_spread_and_fold_torch` (`step()` streaming)."""
    if alignment_mode not in VALID_ALIGNMENT_MODES:
        raise ValueError(f"Unsupported alignment_mode: {alignment_mode}")
    B = u_pockets.shape[0]
    u = u_pockets.astype(dtype, copy=False)  # (B, 4, 48)
    wf = w_fold.astype(dtype, copy=False)    # (B, 4)

    if not use_cdma:
        c_w = UNCODED_WRITE_4_NP.astype(dtype)
        c_r = UNCODED_READ_4_NP.astype(dtype)
        chips = np.einsum("rm,brd->bmd", c_w, u)
        field_bus = chips.reshape(B, 192)
        c_ref = wf @ c_r
        y_fold = 0.25 * np.einsum("bm,bmd->bd", c_ref, chips)
        gamma_eff = 0.25 * (c_ref @ c_w.T)
        return y_fold, gamma_eff, field_bus

    c_w = HADAMARD_4_NP.astype(dtype)
    chips_write = np.einsum("rm,brd->bmd", c_w, u)
    flat_write = chips_write.reshape(B, 192)
    field_bus = flat_write[:, PERM_192_NP]

    if alignment_mode == "aligned":
        c_r = c_w
        inv_p = INV_PERM_192_NP
    elif alignment_mode == "swapped_codes":
        c_r = SWAPPED_READ_4_NP.astype(dtype)
        inv_p = INV_PERM_192_NP
    else:
        c_r = c_w
        inv_p = IDENTITY_192_NP

    chips_read = field_bus[:, inv_p].reshape(B, 4, 48)
    c_ref = wf @ c_r
    y_fold = 0.25 * np.einsum("bm,bmd->bd", c_ref, chips_read)
    if alignment_mode == "unaligned_perm":
        gamma_eff = np.zeros((B, 4), dtype=dtype)
    else:
        gamma_eff = np.maximum(0.0, 0.25 * (c_ref @ c_w.T))
    return y_fold, gamma_eff, field_bus
