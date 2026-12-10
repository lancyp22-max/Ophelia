"""Zero-PyTorch Pure-NumPy Streaming Server (`NumpyScaledMirrorfieldServer`) for Stage 15
Multi-Scale `BPE-4096` `H_8` Mirrorfield CDMA Ecology (`~1.72M` & `~5.18M` Parameters)
(`lumen-2/research/scale_lab/scale_numpy.py`).

CRITICAL INVARIANT: 100% Zero-PyTorch (`torch` is NEVER imported here or in any transitive import!),
so Lumen 2's bundled CPU Python (`codex-primary-runtime`) executes live multi-turn streaming inference
with `< 1e-11` float64 step-by-step parity against `ScaledMirrorfieldH8Ecology.forward_detailed`!
"""
from __future__ import annotations

from pathlib import Path
import sys
from typing import Dict, Optional, Tuple
import numpy as np

HERE = Path(__file__).resolve().parent
MIRRORFIELD_DIR = HERE.parent / "mirrorfield_lab"
COHERENCE_LAB_DIR = HERE.parent / "coherence_lab"
STAGE11_DIR = HERE.parent / "runtime"

for _p in (str(HERE), str(MIRRORFIELD_DIR), str(COHERENCE_LAB_DIR), str(STAGE11_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from mirror_canon import realign_orbits_to_resonance_gravity
from mirrorfield_cdma import HADAMARD_4_NP, build_golden_permutation
from stage11_ecology_numpy import (
    EOT_TOKEN_ID,
    EmbeddedBPETokenizer,
    _hard_silence_np,
    _householder_np,
    _log_softmax_np,
    _qknorm_np,
    _rmsnorm_np,
    _sigmoid_np,
    _silu_np,
    _softplus_np,
)

HADAMARD_8_NP = np.block([[HADAMARD_4_NP, HADAMARD_4_NP], [HADAMARD_4_NP, -HADAMARD_4_NP]]).astype(np.float32)
SWAPPED_ROLES_8_NP = HADAMARD_8_NP[[2, 3, 0, 1, 6, 7, 4, 5], :].copy()
SWAPPED_CLAUSES_8_NP = HADAMARD_8_NP[[4, 5, 6, 7, 0, 1, 2, 3], :].copy()
PERM_384_NP, INV_PERM_384_NP = build_golden_permutation(384)
IDENTITY_384_NP = np.arange(384, dtype=np.int64)
VALID_SCALE_ALIGNMENTS = ("aligned", "swapped_roles", "swapped_clauses", "unaligned_perm")


def cdma_h8_spread_and_fold_numpy(
    u8: np.ndarray,
    w_fold8: np.ndarray,
    alignment_mode: str = "aligned",
    dtype=np.float64,
) -> Tuple[np.ndarray, np.ndarray]:
    B = u8.shape[0]
    c_w = HADAMARD_8_NP.astype(dtype)
    chips_w = np.einsum("rm,brd->bmd", c_w, u8.astype(dtype, copy=False))
    bus = chips_w.reshape(B, 384)[:, PERM_384_NP]

    if alignment_mode == "aligned":
        c_r, inv_p = c_w, INV_PERM_384_NP
    elif alignment_mode == "swapped_roles":
        c_r, inv_p = SWAPPED_ROLES_8_NP.astype(dtype), INV_PERM_384_NP
    elif alignment_mode == "swapped_clauses":
        c_r, inv_p = SWAPPED_CLAUSES_8_NP.astype(dtype), INV_PERM_384_NP
    elif alignment_mode == "unaligned_perm":
        c_r, inv_p = c_w, IDENTITY_384_NP
    else:
        raise ValueError(f"Unsupported H_8 alignment_mode={alignment_mode}")

    chips_r = bus[:, inv_p].reshape(B, 8, 48)
    c_ref = w_fold8.astype(dtype, copy=False) @ c_r
    y_fold = 0.125 * np.einsum("bm,bmd->bd", c_ref, chips_r)
    if alignment_mode == "unaligned_perm":
        gamma8 = np.zeros((B, 8), dtype=dtype)
    else:
        gamma8 = np.maximum(0.0, 0.125 * (c_ref @ c_w.T))
    return y_fold, gamma8


class NumpyScaledMirrorfieldServer:
    """Zero-PyTorch Pure-NumPy Streaming Server for Stage 15 Multi-Scale `BPE-4096` `H_8` Ecology."""

    def __init__(self, arrays: Dict[str, np.ndarray], dtype=np.float64):
        self.dtype = dtype
        self.rung = str(arrays["rung"].item()) if "rung" in arrays else "5p2m"
        self.vocab_size = int(arrays["vocab_size"])
        self.nodes = int(arrays["nodes"])
        self.n_layers = int(arrays["n_layers"])
        self.parameter_count = int(arrays["parameter_count"])
        self.hopfield_steps = int(arrays["hopfield_steps"]) if "hopfield_steps" in arrays else 3

        self.ledger = dict(
            shell1_RootVocab=int(arrays["ledger_vocab"]),
            shell2_3_CoherenceForgeBackbone=int(arrays["ledger_backbone"]),
            shell4_TranslationRelational=int(arrays["ledger_relational"]),
            mirrorfieldH8FoldParams=int(arrays["ledger_fold"]) if "ledger_fold" in arrays else 408,
            cdmaH8SpreadingCodeParams=0,
            shell5_VanguardDialogue=int(arrays["ledger_dialogue"]),
            shell6_7_EmergenceCrownRouter=0,
            totalParameters=int(arrays["parameter_count"]),
        )

        has_bpe = int(arrays["has_bpe"]) == 1
        self.tokenizer: Optional[EmbeddedBPETokenizer] = (
            EmbeddedBPETokenizer(arrays["bpe_merges"]) if has_bpe else None
        )
        self.is_delim = arrays["buf_is_delim"].astype(dtype)
        self.is_punct = arrays["buf_is_punct"].astype(dtype)
        self.is_word_cont = arrays["buf_is_word_cont"].astype(dtype)
        self.is_name_onset = arrays["buf_is_name_onset"].astype(dtype)
        self.is_ws_or_punct = arrays["buf_is_ws_or_punct"].astype(dtype)
        self.char_len = arrays["buf_char_len"].astype(dtype)
        self.is_user_tok = arrays["buf_is_user_tok"].astype(dtype)
        self.is_lumen_word = arrays["buf_is_lumen_word"].astype(dtype)
        self.is_lum_part = arrays["buf_is_lum_part"].astype(dtype)
        self.is_en_part = arrays["buf_is_en_part"].astype(dtype)
        self.is_colon = arrays["buf_is_colon"].astype(dtype)
        self.is_line_end = arrays["buf_is_line_end"].astype(dtype)
        self.delim_drop = arrays["buf_delim_drop"].astype(dtype)
        self.rel_thresh = float(arrays["buf_rel_thresh"]) if "buf_rel_thresh" in arrays else 0.55
        self.dlg_thresh = float(arrays["buf_dlg_thresh"]) if "buf_dlg_thresh" in arrays else 0.55

        tok_bytes = self.tokenizer.token_bytes if self.tokenizer is not None else [bytes([i]) for i in range(self.vocab_size)]
        self.w: Dict[str, np.ndarray] = {}
        for k, v in arrays.items():
            if k.startswith("w_"):
                self.w[k[2:]] = v.astype(dtype)

        tok_chars = np.zeros((self.vocab_size, 12), dtype=np.int64)
        tok_mask = np.zeros((self.vocab_size, 12), dtype=dtype)
        for v in range(self.vocab_size):
            raw = bytes(tok_bytes[v])
            st = raw.lstrip(b" \t\r\n").lower()
            if not st:
                st = raw.lower()
            for j, b in enumerate(st[:12]):
                tok_chars[v, j] = int(b) + 1
                tok_mask[v, j] = 1.0
        ce = self.w["vocab.char_emb"][tok_chars] * tok_mask[:, :, None]
        c_pad = np.pad(ce, ((0, 0), (2, 0), (0, 0)))
        cc = self.w["vocab.char_conv"]
        h_c = (
            np.einsum("vli,oi->vlo", c_pad[:, 0:12, :], cc[:, :, 0])
            + np.einsum("vli,oi->vlo", c_pad[:, 1:13, :], cc[:, :, 1])
            + np.einsum("vli,oi->vlo", c_pad[:, 2:14, :], cc[:, :, 2])
        )
        h_c = _silu_np(h_c) * tok_mask[:, :, None]
        denom = np.maximum(tok_mask.sum(axis=1, keepdims=True), 1.0)
        raw_c = np.concatenate([ce[:, 0, :], h_c.sum(axis=1) / denom], axis=-1)
        self.E_eff = self.w["vocab.E"] + raw_c @ self.w["vocab.char_proj"]
        self.E_norm = _qknorm_np(self.E_eff)
        alpha_mask = (tok_chars[:, 0] >= 49).astype(dtype)[:, None]
        masked_c = raw_c * alpha_mask
        self.C_tok = masked_c / np.sqrt(np.sum(masked_c * masked_c, axis=-1, keepdims=True) + 1e-8)

    @classmethod
    def load(cls, path: Path, dtype=np.float64) -> "NumpyScaledMirrorfieldServer":
        with np.load(path, allow_pickle=False) as data:
            arrays = {k: data[k].copy() for k in data.files}
        return cls(arrays, dtype=dtype)

    def init_state(self, batch_size: int = 1) -> dict:
        B = batch_size
        D = self.nodes
        dt = self.dtype
        return dict(
            t=0,
            prev_delim=np.ones((B,), dtype=dt),
            prev_punct=np.ones((B,), dtype=dt),
            prev_ws_punct=np.ones((B,), dtype=dt),
            clause_id=np.zeros((B,), dtype=dt),
            ut_lag1=np.zeros((B,), dtype=dt),
            ut_lag2=np.zeros((B,), dtype=dt),
            col_lag1=np.zeros((B,), dtype=dt),
            in_user_s=np.zeros((B,), dtype=dt),
            lw_lag1=np.zeros((B,), dtype=dt),
            lp_lag1=np.zeros((B,), dtype=dt),
            lp_lag2=np.zeros((B,), dtype=dt),
            ep_lag1=np.zeros((B,), dtype=dt),
            in_lumen_s=np.zeros((B,), dtype=dt),
            b_macro=np.zeros((B, D), dtype=dt),
            b_convs=[np.zeros((B, 3, D), dtype=dt) for _ in range(self.n_layers)],
            b_hs=[np.zeros((B, D), dtype=dt) for _ in range(self.n_layers)],
            b_uprev=np.zeros((B, D), dtype=dt),
            b_xprev=np.zeros((B, D), dtype=dt),
            b_ks=[],
            b_vs=[],
            r_cloc=np.zeros((B, 3, D), dtype=dt),
            r_hloc=np.zeros((B, D), dtype=dt),
            r_cslot=np.zeros((B, 3, D), dtype=dt),
            r_surv=np.ones((B, 1), dtype=dt),
            r_surv_f=np.ones((B, 1), dtype=dt),
            r_w_word=np.zeros((B, 1), dtype=dt),
            r_topic=np.zeros((B, D), dtype=dt),
            r_subj_f24=np.zeros((B, 24), dtype=dt),
            r_subj_f_den=np.zeros((B, 1), dtype=dt),
            r_subj_m24=np.zeros((B, 24), dtype=dt),
            r_subj_m_den=np.zeros((B, 1), dtype=dt),
            r_subj_c48=np.zeros((B, 48), dtype=dt),
            r_wf24=np.zeros((B, 24), dtype=dt),
            r_wm24=np.zeros((B, 24), dtype=dt),
            r_wmden=np.zeros((B, 1), dtype=dt),
            r_wc48_prev=np.zeros((B, 48), dtype=dt),
            r_obj_tr=np.zeros((B, D), dtype=dt),
            r_objc48_tr=np.zeros((B, 48), dtype=dt),
            r_xprev=np.zeros((B, D), dtype=dt),
            r_fprev=np.zeros((B, D), dtype=dt),
            r_x0prev=np.zeros((B, D), dtype=dt),
            r_c48_prev=np.zeros((B, 48), dtype=dt),
            r_uraw_prev=np.zeros((B, 48), dtype=dt),
            r_kf=[],
            r_vf=[],
            r_ki=[],
            r_vi=[],
            r_valid=[],
            r_cid=[],
            r_pkind=[],
            r_toks=[],
            r_ev_env=np.zeros((B, 1), dtype=dt),
            d_conv=np.zeros((B, 3, D), dtype=dt),
            d_h=np.zeros((B, D), dtype=dt),
            d_uprev=np.zeros((B, D), dtype=dt),
            d_hcprev=np.zeros((B, D), dtype=dt),
            d_x0prev=np.zeros((B, D), dtype=dt),
            d_pk0=[],
            d_pk1=[],
            d_valid0=[],
            d_in_u=[],
            d_wc=[],
            d_toks=[],
            d_ev_env=np.zeros((B, 1), dtype=dt),
        )

    @staticmethod
    def _top2_stats_np(w_arr: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        if w_arr.shape[-1] == 1:
            w1 = w_arr[..., 0:1]
            w2 = np.zeros_like(w1)
        else:
            part = np.sort(w_arr, axis=-1)
            w1 = part[..., -1:]
            w2 = part[..., -2:-1]
        peak_conc = np.clip((w1 + w2 - 0.35) / 0.65, 0.0, 1.0)
        tie = 4.0 * w1 * w2 * peak_conc
        return w1, w1 - w2, tie

    @staticmethod
    def _clause_conv_step(xn: np.ndarray, buf: np.ndarray, after_delim: np.ndarray, cw: np.ndarray, cb: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        c0 = 1.0 - after_delim
        new_buf = buf * c0[:, None, None]
        w4 = np.concatenate([new_buf, xn[:, None, :]], axis=1)
        out = _silu_np(np.sum(w4 * cw[None, :, :], axis=1) + cb)
        return out, w4[:, 1:, :].copy()

    @staticmethod
    def _hopfield_settle_np(
        q0: np.ndarray,
        k_u: np.ndarray,
        s_base: np.ndarray,
        valid_u: np.ndarray,
        t_scale: np.ndarray,
        sink: np.ndarray,
        tie0: np.ndarray,
        w0: np.ndarray,
        d_primary: int,
        steps: int,
    ) -> np.ndarray:
        if steps <= 0 or float(np.max(tie0)) == 0.0:
            return s_base
        s_bias = s_base - np.einsum("bhd,bhsd->bhs", q0 * t_scale, k_u)
        mass0 = np.sum(w0, axis=-1, keepdims=True)
        mu0 = np.einsum("bhs,bhsd->bhd", w0, k_u) / np.maximum(mass0, 1e-6)
        w_curr = w0
        s_curr = s_base
        for _ in range(int(steps)):
            mass_m = np.sum(w_curr, axis=-1, keepdims=True)
            pull_m = np.einsum("bhs,bhsd->bhd", w_curr, k_u)
            mu_m = pull_m / np.maximum(mass_m, 1e-6)
            disc = q0 + tie0 * (0.65 * (pull_m - mass_m * mu0) + 0.55 * (q0 - mu_m))
            xi = np.concatenate([_qknorm_np(disc[..., :d_primary]), _qknorm_np(disc[..., d_primary:])], axis=-1)
            s_curr = np.where(valid_u, np.einsum("bhd,bhsd->bhs", xi * t_scale, k_u) + s_bias, -1e9)
            sca = np.concatenate([s_curr, sink], axis=-1)
            wc = np.exp(sca - np.max(sca, axis=-1, keepdims=True))
            w_curr = (wc / np.sum(wc, axis=-1, keepdims=True))[..., :-1]
        return s_curr

    def step(
        self,
        state: dict,
        tok_idx: np.ndarray,
        mode: str = "ecology",
        hopfield_steps_override: Optional[int] = None,
        alignment_mode: str = "aligned",
    ) -> Tuple[dict, np.ndarray, dict]:
        if alignment_mode not in VALID_SCALE_ALIGNMENTS:
            raise ValueError(f"Unsupported alignment_mode={alignment_mode}")
        w = self.w
        B = tok_idx.shape[0]
        D = self.nodes
        V = self.vocab_size
        dt = self.dtype
        t = state["t"]
        h_steps = self.hopfield_steps if hopfield_steps_override is None else int(hopfield_steps_override)

        x0 = self.E_eff[tok_idx]
        delim_curr = self.is_delim[tok_idx]
        punct_curr = self.is_punct[tok_idx]
        word_cont_curr = self.is_word_cont[tok_idx]
        name_onset_curr = self.is_name_onset[tok_idx]
        ws_punct_curr = self.is_ws_or_punct[tok_idx]
        c_len_curr = self.char_len[tok_idx]
        ut_curr = self.is_user_tok[tok_idx]
        lw_curr = self.is_lumen_word[tok_idx]
        lp_curr = self.is_lum_part[tok_idx]
        ep_curr = self.is_en_part[tok_idx]
        col_curr = self.is_colon[tok_idx]
        le_curr = self.is_line_end[tok_idx]

        u_start = state["ut_lag2"] * state["col_lag1"]
        u_keep = 1.0 - le_curr
        state["in_user_s"] = u_keep * state["in_user_s"] + u_keep * u_start
        in_user_curr = np.clip(state["in_user_s"], 0.0, 1.0)
        state["ut_lag2"] = state["ut_lag1"].copy()
        state["ut_lag1"] = ut_curr
        state["col_lag1"] = col_curr

        l_match = np.clip(state["lw_lag1"] + state["lp_lag2"] * state["ep_lag1"], 0.0, 1.0)
        state["in_lumen_s"] = u_keep * state["in_lumen_s"] + u_keep * (l_match * col_curr)
        in_lumen_curr = np.clip(state["in_lumen_s"], 0.0, 1.0)
        state["lw_lag1"] = lw_curr
        state["lp_lag2"] = state["lp_lag1"].copy()
        state["lp_lag1"] = lp_curr
        state["ep_lag1"] = ep_curr

        after_delim = state["prev_delim"].copy()
        after_punct = state["prev_punct"].copy()
        prev_ws_punct = state["prev_ws_punct"].copy()
        state["prev_delim"] = delim_curr
        state["prev_punct"] = punct_curr
        state["prev_ws_punct"] = ws_punct_curr
        state["clause_id"] = state["clause_id"] + (after_delim > 0.5).astype(dt)
        state["t"] = t + 1

        # --- SHELLS 2–3: MULTI-LAYER SCALED BACKBONE ORGAN ---
        b_mac_prev = state["b_macro"].copy() if t > 0 else np.zeros((B, D), dtype=dt)
        z_mac = _sigmoid_np(x0 * w["backbone.mac_wz"] + w["backbone.mac_bz"])
        state["b_macro"] = (1.0 - z_mac) * state["b_macro"] + z_mac * np.tanh(_householder_np(x0, w["backbone.H_descend"]))

        xb = x0 + 0.12 * np.tanh(w["backbone.rifq_gain"]) * b_mac_prev
        u_last = xb
        for i in range(self.n_layers):
            pfx = f"backbone.layers.{i}"
            xn = _rmsnorm_np(xb, w[f"{pfx}.norm_in"])
            cw_win = np.concatenate([state["b_convs"][i], xn[:, None, :]], axis=1)
            state["b_convs"][i] = cw_win[:, 1:, :].copy()
            u_l = _silu_np(np.sum(cw_win * w[f"{pfx}.conv_w"][None, :, :], axis=1) + w[f"{pfx}.conv_b"])
            z_l = _sigmoid_np(u_l @ w[f"{pfx}.W_z"] + w[f"{pfx}.b_z"])
            state["b_hs"][i] = (1.0 - z_l) * state["b_hs"][i] + z_l * np.tanh(u_l @ w[f"{pfx}.W_a"] + w[f"{pfx}.b_a"])
            xb = xb + state["b_hs"][i] @ w[f"{pfx}.W_out"]
            xm = _rmsnorm_np(xb, w[f"{pfx}.norm_mlp"])
            xb = xb + (_silu_np(xm @ w[f"{pfx}.W_gate"]) * (xm @ w[f"{pfx}.W_up"])) @ w[f"{pfx}.W_down"]
            u_last = u_l

        bu_prev = state["b_uprev"].copy()
        bx_prev = state["b_xprev"].copy()
        state["b_uprev"] = u_last.copy()
        state["b_xprev"] = xb.copy()

        ks_curr = np.concatenate([
            _qknorm_np(bu_prev[:, None, :] * w["backbone.sk_foc"][None, :, :]),
            _qknorm_np(bx_prev[:, None, :] * w["backbone.sk_x"][None, :, :]),
        ], axis=-1)
        vs_curr = _householder_np(xb, w["backbone.H_sval"])[:, None, :] * w["backbone.sv_gate"][None, :, :]
        state["b_ks"].append(ks_curr)
        state["b_vs"].append(vs_curr)

        if t <= 1:
            echo_ctx = np.zeros((B, D), dtype=dt)
        else:
            qs = np.concatenate([
                _qknorm_np(u_last[:, None, :] * w["backbone.sq_foc"][None, :, :]),
                _qknorm_np(xb[:, None, :] * w["backbone.sq_x"][None, :, :]),
            ], axis=-1)
            ks_all = np.stack(state["b_ks"][:-1], axis=2)
            vs_all = np.stack(state["b_vs"][:-1], axis=2)
            ts_scale = np.exp(np.clip(w["backbone.s_temp"], -1.5, 3.8))[None, :, None]
            ss = np.einsum("bhd,bhsd->bhs", qs * ts_scale, ks_all)
            ss[:, :, 0] = -1e9
            ab_s = np.broadcast_to(w["backbone.s_abstain"][None, :, None], (B, 2, 1))
            ss_cat = np.concatenate([ss, ab_s], axis=-1)
            ws = np.exp(ss_cat - np.max(ss_cat, axis=-1, keepdims=True))
            ws = (ws / np.sum(ws, axis=-1, keepdims=True))[..., :-1]
            echo_ctx = np.sum(np.einsum("bhs,bhsd->bhd", ws, vs_all), axis=1)

        h_final = _rmsnorm_np(xb + echo_ctx, w["backbone.norm_final"])
        ell_base = _log_softmax_np(h_final @ self.E_eff.T + w["vocab.c"])

        if mode == "backbone_only":
            z_tel = np.zeros((B,), dtype=dt)
            rings = realign_orbits_to_resonance_gravity("witness", active_mirror_id=1)
            return state, ell_base, dict(
                g_r=z_tel, g_c=z_tel, ptr_mass=z_tel, conflict=z_tel,
                p_fold=np.full((B, 8), 0.125, dtype=dt), n_eff=np.ones((B,), dtype=dt),
                resonanceState="witness", activeMirrorId=1, mirrorRings=rings,
                mirrorfieldArm=f"scale_{self.rung}_h8", alignmentMode=alignment_mode, hopfieldSteps=h_steps,
            )

        # --- SHELL 5: VANGUARD DIALOGUE + VELATHIR POINTER ORGAN ---
        xn_d = _rmsnorm_np(x0, w["dialogue.norm_in"])
        dc_w = np.concatenate([state["d_conv"], xn_d[:, None, :]], axis=1)
        state["d_conv"] = dc_w[:, 1:, :].copy()
        u_c = _silu_np(np.sum(dc_w * w["dialogue.conv_w"][None, :, :], axis=1) + w["dialogue.conv_b"])
        u_mix = u_c + (u_c @ w["dialogue.W_mem_in"]) @ w["dialogue.W_mem_out"] if "dialogue.W_mem_in" in w else u_c
        zd = _sigmoid_np(u_mix * w["dialogue.wz"] + w["dialogue.bz"])
        state["d_h"] = (1.0 - zd) * state["d_h"] + zd * np.tanh(u_mix)
        xd = x0 + 0.55 * state["d_h"]
        xmd = _rmsnorm_np(xd, w["dialogue.norm_mlp"])
        h_c = _rmsnorm_np(xd + (_silu_np(xmd @ w["dialogue.W_gate"]) * (xmd @ w["dialogue.W_up"])) @ w["dialogue.W_down"], w["dialogue.norm_out"])

        u_prev = state["d_uprev"].copy()
        hc_prev = state["d_hcprev"].copy()
        x0_prev_d = state["d_x0prev"].copy()
        state["d_uprev"] = u_c.copy()
        state["d_hcprev"] = h_c.copy()
        state["d_x0prev"] = x0.copy()

        pk0_curr = _qknorm_np((u_prev + 0.50 * hc_prev) @ w["dialogue.W_pk0"])
        pk1_curr = _qknorm_np(x0_prev_d * w["dialogue.p_ind_w"])
        state["d_pk0"].append(pk0_curr)
        state["d_pk1"].append(pk1_curr)
        in_u_b = in_user_curr > 0.5
        state["d_valid0"].append(in_u_b & ((1.0 - after_punct) > 0.5) & (name_onset_curr > 0.5))
        state["d_in_u"].append(in_u_b)
        state["d_wc"].append(word_cont_curr.copy())
        state["d_toks"].append(tok_idx.copy())

        c_trig = _sigmoid_np(_silu_np(state["d_h"] @ w["dialogue.W_ev1"] + w["dialogue.b_ev1"]) @ w["dialogue.W_ev2"] + w["dialogue.b_ev2"])
        not_eot = (tok_idx != 30).astype(dt)[:, None]
        state["d_ev_env"] = np.maximum(c_trig, not_eot * 0.995 * state["d_ev_env"])
        ev_c = np.clip(state["d_ev_env"], 0.0, 1.0)
        g_c_raw = _hard_silence_np(ev_c, threshold=self.dlg_thresh, span=0.22)
        g_c = g_c_raw * in_lumen_curr[:, None]

        ptr_mass_out = np.zeros((B,), dtype=dt)
        if np.any(g_c > 0.0) or mode == "dialogue_only":
            temp_d = np.exp(np.clip(w["dialogue.dlg_temp"], -1.0, 2.8)) / np.sqrt(float(D))
            gen_logits = (_householder_np(h_c, w["dialogue.H_gen"]) @ self.E_norm.T) * temp_d
            if V > 30:
                gen_logits[:, 30] = gen_logits[:, 30] + w["dialogue.eot_bias"]
            log_p_gen = _log_softmax_np(gen_logits)
            if t == 0:
                w_ptr0 = np.zeros((B, 1), dtype=dt)
                w_ptr1 = np.zeros((B, 1), dtype=dt)
            else:
                pk0_all = np.stack(state["d_pk0"], axis=1)
                pq0 = _qknorm_np((u_c + 0.50 * h_c) @ w["dialogue.W_pq0"])
                t0 = np.exp(np.clip(w["dialogue.ptr_temp"][0], -1.0, 4.0))
                s_ptr0 = np.where(np.stack(state["d_valid0"], axis=1), np.einsum("bd,bsd->bs", pq0 * t0, pk0_all), -1e9)
                s_ptr0[:, 0] = -1e9
                ab0 = np.full((B, 1), w["dialogue.ptr_abstain"][0], dtype=dt)
                sp0_a = np.concatenate([s_ptr0, ab0], axis=-1)
                w_ptr0 = np.exp(sp0_a - np.max(sp0_a, axis=-1, keepdims=True)); w_ptr0 = (w_ptr0 / np.sum(w_ptr0, axis=-1, keepdims=True))[:, :-1]

                pk1_all = np.stack(state["d_pk1"], axis=1)
                pq1 = _qknorm_np(x0 * w["dialogue.p_ind_w"])
                t1 = np.exp(np.clip(w["dialogue.ptr_temp"][1], -1.0, 4.0))
                s_ptr1 = np.einsum("bd,bsd->bs", pq1 * t1, pk1_all) + 0.25 * np.clip(np.arange(t + 1, dtype=dt) / 32.0, 0.0, 2.5)[None, :]
                s_ptr1 = np.where(np.stack(state["d_in_u"], axis=1), s_ptr1, -1e9)
                s_ptr1[:, 0] = -1e9
                s_ptr1[:, t] = -1e9
                ab1 = np.full((B, 1), w["dialogue.ptr_abstain"][1], dtype=dt)
                sp1_a = np.concatenate([s_ptr1, ab1], axis=-1)
                w_ptr1_all = np.exp(sp1_a - np.max(sp1_a, axis=-1, keepdims=True)); w_ptr1_all = (w_ptr1_all / np.sum(w_ptr1_all, axis=-1, keepdims=True))[:, :-1]
                w_ptr1 = w_ptr1_all * np.stack(state["d_wc"], axis=1) * (1.0 - punct_curr)[:, None]

            w0_mass = np.sum(w_ptr0, axis=-1, keepdims=True)
            w1_mass = np.sum(w_ptr1, axis=-1, keepdims=True)
            gate_in = np.concatenate([h_c + 0.30 * u_c, w0_mass, w1_mass], axis=-1)
            mix_g = _sigmoid_np((u_c + 0.50 * h_c) @ w["dialogue.W_copy_mix"] + w["dialogue.b_copy_mix"])
            copy_logit = gate_in @ w["dialogue.W_copy_gate"] + w["dialogue.b_copy_gate"]
            copy_gate = _hard_silence_np(_sigmoid_np(copy_logit), threshold=0.45, span=0.45)
            ptr_raw = mix_g[:, 0:1] * w_ptr0 + mix_g[:, 1:2] * w_ptr1
            norm_scale = np.minimum(0.92 / np.maximum(np.sum(ptr_raw, axis=-1, keepdims=True), 1e-6), 1.0)
            ptr_attn = copy_gate * (ptr_raw * norm_scale)
            ptr_mass = np.clip(np.sum(ptr_attn, axis=-1, keepdims=True), 0.0, 0.92)
            ptr_mass_out = ptr_mass[:, 0]

            p_copy = np.zeros((B, V), dtype=dt)
            toks_arr = np.stack(state["d_toks"], axis=1)
            for b_i in range(B):
                np.add.at(p_copy[b_i], toks_arr[b_i], ptr_attn[b_i])
            log_p_c = _log_softmax_np(np.logaddexp(np.log(np.maximum(1.0 - ptr_mass, 1e-6)) + log_p_gen, np.log(p_copy + 1e-12)))
            delta_ell_c = _sigmoid_np(w["dialogue.trust_raw"]) * (log_p_c - ell_base)
        else:
            delta_ell_c = np.zeros((B, V), dtype=dt)

        # --- SHELL 4: COMPETITIVE CROSS-CLAUSE `H_8` MIRRORFIELD CDMA RELATIONAL ORGAN ---
        keep_c = (1.0 - after_delim)[:, None]
        not_delim = (1.0 - delim_curr)[:, None]

        xn_loc = _rmsnorm_np(x0, w["relational.norm_loc"])
        fl, state["r_cloc"] = self._clause_conv_step(xn_loc, state["r_cloc"], after_delim, w["relational.conv_loc_w"], w["relational.conv_loc_b"])
        zl = _sigmoid_np(fl * w["relational.loc_wz"] + w["relational.loc_bz"])
        keep_local = 1.0 - after_delim[:, None] * self.delim_drop[None, :]
        state["r_hloc"] = keep_local * (1.0 - zl) * state["r_hloc"] + zl * np.tanh(fl)

        x_pre = x0 + 0.35 * state["r_hloc"]
        xm = _rmsnorm_np(x_pre, w["relational.norm_mlp"])
        x_loc = x_pre + (_silu_np(xm @ w["relational.W_gate"]) * (xm @ w["relational.W_up"])) @ w["relational.W_down"]

        xn_slot = _rmsnorm_np(x_loc, w["relational.norm_slot"])
        focus, state["r_cslot"] = self._clause_conv_step(xn_slot, state["r_cslot"], after_delim, w["relational.conv_slot_w"], w["relational.conv_slot_b"])

        mid_wc = (word_cont_curr * (1.0 - after_delim) * (1.0 - prev_ws_punct))[:, None]
        g_on = _sigmoid_np(xn_slot @ w["relational.W_onset"] + w["relational.b_onset"])
        g_on_eff = (1.0 - mid_wc) * g_on
        drain = 1.0 - 0.78 * g_on_eff
        bud_before = np.where(after_delim[:, None] > 0.5, np.ones_like(state["r_surv"]), state["r_surv"])
        w_onset = bud_before * (0.78 * g_on_eff)
        state["r_surv"] = (keep_c * state["r_surv"] + after_delim[:, None]) * drain
        w_word = mid_wc * state["r_w_word"] + w_onset
        state["r_w_word"] = w_word.copy()

        drain_f = 1.0 - 0.92 * g_on_eff
        bud_f_before = np.where(after_delim[:, None] > 0.5, np.ones_like(state["r_surv_f"]), state["r_surv_f"])
        w_first = bud_f_before * (0.92 * g_on_eff)
        state["r_surv_f"] = (keep_c * state["r_surv_f"] + after_delim[:, None]) * drain_f

        topic_prev = keep_c * state["r_topic"]
        subj_c48_prev = keep_c * state["r_subj_c48"]
        word_c48_prev = keep_c * state["r_wc48_prev"]
        focus_lag1 = keep_c * state["r_fprev"]
        x_lag1 = keep_c * state["r_xprev"]
        obj_query_src = keep_c * state["r_obj_tr"]
        obj_c48_prev = keep_c * state["r_objc48_tr"]

        subj_src = 0.70 * x0 + 0.30 * x_loc
        state["r_topic"] = keep_c * state["r_topic"] + (w_word * not_delim) * subj_src

        c_curr = self.C_tok[tok_idx]
        w_f_nd = w_first * not_delim
        w_m_nd = w_word * c_len_curr[:, None] * not_delim
        state["r_subj_f24"] = keep_c * state["r_subj_f24"] + w_f_nd * c_curr[:, :24]
        state["r_subj_f_den"] = keep_c * state["r_subj_f_den"] + w_f_nd
        state["r_subj_m24"] = keep_c * state["r_subj_m24"] + w_m_nd * c_curr[:, 24:]
        state["r_subj_m_den"] = keep_c * state["r_subj_m_den"] + w_m_nd
        c48_raw = np.concatenate([
            state["r_subj_f24"] / np.maximum(state["r_subj_f_den"], 1e-6),
            state["r_subj_m24"] / np.maximum(state["r_subj_m_den"], 1e-6),
        ], axis=-1)
        state["r_subj_c48"] = c48_raw / np.sqrt(np.sum(c48_raw * c48_raw, axis=-1, keepdims=True) + 1e-8)

        onset_nd = (1.0 - mid_wc) * not_delim
        state["r_wf24"] = mid_wc * state["r_wf24"] + onset_nd * c_curr[:, :24]
        state["r_wm24"] = mid_wc * state["r_wm24"] + (c_len_curr[:, None] * not_delim) * c_curr[:, 24:]
        state["r_wmden"] = mid_wc * state["r_wmden"] + (c_len_curr[:, None] * not_delim)
        wc48_raw = np.concatenate([state["r_wf24"], state["r_wm24"] / np.maximum(state["r_wmden"], 1e-6)], axis=-1)
        word_c48 = wc48_raw / np.sqrt(np.sum(wc48_raw * wc48_raw, axis=-1, keepdims=True) + 1e-8)
        state["r_wc48_prev"] = word_c48.copy()

        g_obj = _sigmoid_np(xn_slot @ w["relational.W_obj_sal"] + w["relational.b_obj_sal"]) * not_delim
        state["r_obj_tr"] = keep_c * (1.0 - 0.5 * g_obj) * state["r_obj_tr"] + g_obj * x_loc
        state["r_objc48_tr"] = keep_c * (1.0 - 0.5 * g_obj) * state["r_objc48_tr"] + g_obj * word_c48
        state["r_xprev"] = x_loc.copy()
        state["r_fprev"] = focus.copy()

        gc_f = _softplus_np(w["relational.fq_c48_gain"])[None, :, None]
        gc_i = _softplus_np(w["relational.iq_c48_gain"])[None, :, None]

        kf_t = np.concatenate([
            _qknorm_np(np.concatenate([_qknorm_np(topic_prev[:, None, :] * w["relational.fk_top"][None, :, :]), _qknorm_np(subj_c48_prev[:, None, :]) * gc_f], axis=-1)),
            _qknorm_np(focus_lag1[:, None, :] * w["relational.fk_foc"][None, :, :]),
        ], axis=-1)
        k_obj_base = _householder_np(x_loc, w["relational.H_ikey"])
        ki_t = np.concatenate([
            _qknorm_np(np.concatenate([_qknorm_np(k_obj_base[:, None, :] * w["relational.ik_obj"][None, :, :]), _qknorm_np(word_c48[:, None, :]) * gc_i], axis=-1)),
            _qknorm_np(focus_lag1[:, None, :] * w["relational.ik_cue"][None, :, :]),
        ], axis=-1)
        vf_t = c_curr[:, None, :] * _softplus_np(w["relational.char_f_gain"])[None, :, None]
        vi_t = subj_c48_prev[:, None, :] * _softplus_np(w["relational.char_i_gain"])[None, :, None]
        pkind_curr = _qknorm_np(state["r_x0prev"] * w["relational.r_ind_w"])
        state["r_x0prev"] = x0.copy()

        state["r_kf"].append(kf_t)
        state["r_vf"].append(vf_t)
        state["r_ki"].append(ki_t)
        state["r_vi"].append(vi_t)
        state["r_valid"].append(not_delim[:, 0] > 0.5)
        state["r_cid"].append(state["clause_id"].copy())
        state["r_pkind"].append(pkind_curr)
        state["r_toks"].append(tok_idx.copy())

        qf_t = _qknorm_np(np.concatenate([_qknorm_np(state["r_topic"][:, None, :] * w["relational.fq_top"][None, :, :]), _qknorm_np(state["r_subj_c48"][:, None, :]) * gc_f], axis=-1))
        qf_f = _qknorm_np(focus[:, None, :] * w["relational.fq_foc"][None, :, :])
        qf_pos = np.concatenate([qf_t, qf_f], axis=-1)
        qi_o0 = np.concatenate([_qknorm_np(x_lag1 * w["relational.iq_obj"][0]), _qknorm_np(word_c48_prev) * gc_i[:, 0, :]], axis=-1)
        qi_o1 = np.concatenate([_qknorm_np(obj_query_src * w["relational.iq_obj"][1]), _qknorm_np(obj_c48_prev) * gc_i[:, 1, :]], axis=-1)
        qi_obj = _qknorm_np(np.stack([qi_o0, qi_o1], axis=1))
        qi_cue = _qknorm_np(focus[:, None, :] * w["relational.iq_cue"][None, :, :])
        qi_pos = np.concatenate([qi_obj, qi_cue], axis=-1)

        tf = np.exp(np.clip(w["relational.slot_temp"][:2], -2.0, 4.0))[None, :, None]
        ti = np.exp(np.clip(w["relational.slot_temp"][2:], -2.0, 4.0))[None, :, None]

        if t == 0:
            kf_u = state["r_kf"][0][:, :, None, :]
            ki_u = state["r_ki"][0][:, :, None, :]
            vf_u = state["r_vf"][0][:, :, None, :]
            vi_u = state["r_vi"][0][:, :, None, :]
            valid_prior = np.zeros((B, 1, 1), dtype=bool)
            cid_u = state["r_cid"][0][:, None]
        else:
            kf_u = np.stack(state["r_kf"][:-1], axis=2)
            ki_u = np.stack(state["r_ki"][:-1], axis=2)
            vf_u = np.stack(state["r_vf"][:-1], axis=2)
            vi_u = np.stack(state["r_vi"][:-1], axis=2)
            valid_u = np.stack(state["r_valid"][:-1], axis=1)[:, None, :]
            cid_u = np.stack(state["r_cid"][:-1], axis=1)
            prior_u = (state["clause_id"][:, None] > cid_u)[:, None, :]
            valid_prior = valid_u & prior_u

        sink_f = np.broadcast_to(w["relational.abstain_logit"][:2][None, :, None], (B, 2, 1))
        sink_i = np.broadcast_to(w["relational.abstain_logit"][2:][None, :, None], (B, 2, 1))

        sf_pos = np.where(valid_prior, np.einsum("bhd,bhsd->bhs", qf_pos * tf, kf_u), -1e9)
        si_pos = np.where(valid_prior, np.einsum("bhd,bhsd->bhs", qi_pos * ti, ki_u), -1e9)
        sfpa = np.concatenate([sf_pos, sink_f], axis=-1)
        sipa = np.concatenate([si_pos, sink_i], axis=-1)
        wf_pos = np.exp(sfpa - np.max(sfpa, axis=-1, keepdims=True)); wf_pos = (wf_pos / np.sum(wf_pos, axis=-1, keepdims=True))[..., :-1]
        wi_pos = np.exp(sipa - np.max(sipa, axis=-1, keepdims=True)); wi_pos = (wi_pos / np.sum(wi_pos, axis=-1, keepdims=True))[..., :-1]
        _, _, tie_f = self._top2_stats_np(wf_pos)
        _, _, tie_i = self._top2_stats_np(wi_pos)

        qf_flip = np.concatenate([-qf_t, qf_f], axis=-1)
        qi_flip = np.concatenate([-qi_obj, qi_cue], axis=-1)
        sf_flip = np.where(valid_prior, np.einsum("bhd,bhsd->bhs", qf_flip * tf, kf_u), -1e9)
        si_flip = np.where(valid_prior, np.einsum("bhd,bhsd->bhs", qi_flip * ti, ki_u), -1e9)

        fg_f = _softplus_np(w["relational.flip_focus_gain"][:2])[None, :, None]
        fg_i = _softplus_np(w["relational.flip_focus_gain"][2:])[None, :, None]
        sf_res = np.where(valid_prior, sf_pos + fg_f * tie_f * 0.5 * (sf_pos - sf_flip), -1e9)
        si_res = np.where(valid_prior, si_pos + fg_i * tie_i * 0.5 * (si_pos - si_flip), -1e9)

        if h_steps > 0:
            sfra0 = np.concatenate([sf_res, sink_f], axis=-1)
            sira0 = np.concatenate([si_res, sink_i], axis=-1)
            wf_r0 = np.exp(sfra0 - np.max(sfra0, axis=-1, keepdims=True)); wf_r0 = (wf_r0 / np.sum(wf_r0, axis=-1, keepdims=True))[..., :-1]
            wi_r0 = np.exp(sira0 - np.max(sira0, axis=-1, keepdims=True)); wi_r0 = (wi_r0 / np.sum(wi_r0, axis=-1, keepdims=True))[..., :-1]
            sf_res = self._hopfield_settle_np(qf_pos, kf_u, sf_res, valid_prior, tf, sink_f, tie_f, wf_r0, D + 48, h_steps)
            si_res = self._hopfield_settle_np(qi_pos, ki_u, si_res, valid_prior, ti, sink_i, tie_i, wi_r0, D + 48, h_steps)

        sfra = np.concatenate([sf_res, sink_f], axis=-1)
        sira = np.concatenate([si_res, sink_i], axis=-1)
        wf_res = np.exp(sfra - np.max(sfra, axis=-1, keepdims=True)); wf_res = (wf_res / np.sum(wf_res, axis=-1, keepdims=True))[..., :-1]
        wi_res = np.exp(sira - np.max(sira, axis=-1, keepdims=True)); wi_res = (wi_res / np.sum(wi_res, axis=-1, keepdims=True))[..., :-1]

        w1_res_f, gap_res_f, post_tie_f = self._top2_stats_np(wf_res)
        w1_res_i, gap_res_i, post_tie_i = self._top2_stats_np(wi_res)

        sffa = np.concatenate([sf_flip, sink_f], axis=-1)
        sifa = np.concatenate([si_flip, sink_i], axis=-1)
        wf_fl = np.exp(sffa - np.max(sffa, axis=-1, keepdims=True)); wf_fl = (wf_fl / np.sum(wf_fl, axis=-1, keepdims=True))[..., :-1]
        wi_fl = np.exp(sifa - np.max(sifa, axis=-1, keepdims=True)); wi_fl = (wi_fl / np.sum(wi_fl, axis=-1, keepdims=True))[..., :-1]

        sub_f = _sigmoid_np(w["relational.flip_sub_raw"][:2])[None, :, None] * tie_f
        sub_i = _sigmoid_np(w["relational.flip_sub_raw"][2:])[None, :, None] * tie_i

        odd_m = ((np.round(cid_u).astype(np.int64) % 2) == 1).astype(dt)[:, None, :]
        even_m = 1.0 - odd_m
        wf_a, wf_b = wf_res * odd_m, wf_res * even_m
        wi_a, wi_b = wi_res * odd_m, wi_res * even_m

        u_fa = np.einsum("bhs,bhsd->bhd", wf_a, vf_u) - sub_f * np.einsum("bhs,bhsd->bhd", wf_fl * odd_m, vf_u)
        u_ia = np.einsum("bhs,bhsd->bhd", wi_a, vi_u) - sub_i * np.einsum("bhs,bhsd->bhd", wi_fl * odd_m, vi_u)
        u_fb = np.einsum("bhs,bhsd->bhd", wf_b, vf_u) - sub_f * np.einsum("bhs,bhsd->bhd", wf_fl * even_m, vf_u)
        u_ib = np.einsum("bhs,bhsd->bhd", wi_b, vi_u) - sub_i * np.einsum("bhs,bhsd->bhd", wi_fl * even_m, vi_u)
        u8 = np.concatenate([u_fa, u_ia, u_fb, u_ib], axis=1)  # (B, 8, 48)

        p_fa = np.max(wf_a, axis=-1)
        p_ia = np.max(wi_a, axis=-1)
        p_fb = np.max(wf_b, axis=-1)
        p_ib = np.max(wi_b, axis=-1)
        peak_8 = np.concatenate([p_fa, p_ia, p_fb, p_ib], axis=-1)
        gf_2 = gap_res_f[:, :, 0]
        gi_2 = gap_res_i[:, :, 0]
        margin_8 = np.concatenate([
            0.5 * (p_fa - p_fb) + 0.5 * gf_2,
            0.5 * (p_ia - p_ib) + 0.5 * gi_2,
            0.5 * (p_fb - p_fa) + 0.5 * gf_2,
            0.5 * (p_ib - p_ia) + 0.5 * gi_2,
        ], axis=-1)

        h_fold_ctx = _qknorm_np(x_loc) @ w["relational.W_fold_ctx"]
        fold_in = np.concatenate([peak_8, margin_8, h_fold_ctx], axis=-1)
        fold_logits = fold_in @ w["relational.W_fold_head8"] + w["relational.b_fold_head8"]
        pf_ex = np.exp(fold_logits - np.max(fold_logits, axis=-1, keepdims=True))
        p_fold8 = pf_ex / np.sum(pf_ex, axis=-1, keepdims=True)
        w_fold8 = 2.0 * p_fold8
        n_eff = np.exp(-np.sum(p_fold8 * np.log(np.maximum(p_fold8, 1e-8)), axis=-1))

        c48_step, gamma8 = cdma_h8_spread_and_fold_numpy(u8, w_fold8, alignment_mode=alignment_mode, dtype=dt)
        is_space = (tok_idx == 32).astype(dt)[:, None]
        c48_tot = c48_step + is_space * state["r_c48_prev"]
        state["r_c48_prev"] = c48_step.copy()

        u_sum_raw = 0.5 * np.sum(u8, axis=1)
        u_tot_raw = u_sum_raw + is_space * state["r_uraw_prev"]
        state["r_uraw_prev"] = u_sum_raw.copy()

        conflict = np.maximum(np.max(post_tie_f[:, :, 0], axis=1), np.max(post_tie_i[:, :, 0], axis=1))
        max_w1 = np.maximum(np.max(w1_res_f[:, :, 0], axis=1, keepdims=True), np.max(w1_res_i[:, :, 0], axis=1, keepdims=True))

        ctx_cue = _qknorm_np(x0) @ w["relational.W_ev_ctx"]
        c48_norm = np.sqrt(np.sum(u_tot_raw * u_tot_raw, axis=-1, keepdims=True) + 1e-8)
        ev_feat = np.concatenate([ctx_cue, w1_res_f[:, :, 0], gap_res_f[:, :, 0], w1_res_i[:, :, 0], gap_res_i[:, :, 0], c48_norm], axis=-1)
        r_trig = _sigmoid_np(_silu_np(ev_feat @ w["relational.W_ev1"] + w["relational.b_ev1"]) @ w["relational.W_ev2"] + w["relational.b_ev2"])
        stress_pull = np.clip(np.maximum((max_w1 - 0.22) / 0.18, conflict[:, None] * 3.0), 0.0, 1.0)
        r_trig_eff = r_trig * stress_pull

        state["r_ev_env"] = np.maximum(r_trig_eff, keep_c * 0.86 * state["r_ev_env"])
        ev_r = np.clip(state["r_ev_env"], 0.0, 1.0)
        g_r_raw = _hard_silence_np(ev_r, threshold=self.rel_thresh, span=0.22)
        calm_suppress = np.clip(1.0 - 2.0 * g_c, 0.0, 1.0)
        g_r_eff = g_r_raw if mode == "relational_only" else (g_r_raw * calm_suppress)

        if np.any(g_r_eff > 0.0) and mode in ("relational_only", "ecology"):
            sub_g = _sigmoid_np(x_loc @ w["relational.W_sub_mix"] + w["relational.b_sub_mix"])
            temp_r = np.exp(np.clip(w["relational.rel_temp"], 1.2, 3.6))
            char_logits = ((c48_tot * (1.0 - sub_g)) @ self.C_tok.T) * temp_r
            char_logits[:, 32] = char_logits[:, 32] + w["relational.space_logit"]
            log_p_char = _log_softmax_np(char_logits)

            if t == 0:
                ptr_r_attn = np.zeros((B, 1), dtype=dt)
                r_toks_sub = np.stack(state["r_toks"], axis=1)
            else:
                pf_w = _sigmoid_np(w["relational.ptr_f_mix"])[None, :, None]
                gam_fa = gamma8[:, 0:2, None]
                gam_fb = gamma8[:, 4:6, None]
                wf_weighted = np.sum(wf_a * pf_w * gam_fa + wf_b * pf_w * gam_fb, axis=1)
                if t == 1:
                    w_ind = np.zeros((B, 1), dtype=dt)
                else:
                    pkind_all = np.stack(state["r_pkind"][:-1], axis=1)
                    pq_ind = _qknorm_np(x0 * w["relational.r_ind_w"])
                    t_ind = np.exp(np.clip(w["relational.r_ind_temp"], -1.0, 4.0))
                    s_ind = np.einsum("bd,bsd->bs", pq_ind * t_ind, pkind_all)
                    s_ind[:, 0] = -1e9
                    ab_ind = np.full((B, 1), w["relational.r_ind_abstain"], dtype=dt)
                    sia_ind = np.concatenate([s_ind, ab_ind], axis=-1)
                    w_ind = np.exp(sia_ind - np.max(sia_ind, axis=-1, keepdims=True)); w_ind = (w_ind / np.sum(w_ind, axis=-1, keepdims=True))[:, :-1]
                ptr_r_attn = wf_weighted + sub_g * w_ind
                r_toks_sub = np.stack(state["r_toks"][:-1], axis=1)

            ptr_r_mass = np.clip(np.sum(ptr_r_attn, axis=-1, keepdims=True), 0.0, 0.92)
            p_copy_r = np.zeros((B, V), dtype=dt)
            for b_i in range(B):
                np.add.at(p_copy_r[b_i], r_toks_sub[b_i], ptr_r_attn[b_i])
            log_p_r = _log_softmax_np(np.logaddexp(np.log(np.maximum(1.0 - ptr_r_mass, 1e-6)) + log_p_char, np.log(p_copy_r + 1e-12)))
            delta_ell_r = _sigmoid_np(w["relational.trust_raw"]) * (log_p_r - ell_base)
        else:
            delta_ell_r = np.zeros((B, V), dtype=dt)

        if mode == "relational_only":
            logits = ell_base + g_r_eff * delta_ell_r
            g_c_out = np.zeros((B,), dtype=dt)
            g_r_out = g_r_eff[:, 0]
        elif mode == "dialogue_only":
            logits = ell_base + g_c * delta_ell_c
            g_r_out = np.zeros((B,), dtype=dt)
            g_c_out = g_c[:, 0]
            conflict = np.zeros((B,), dtype=dt)
        else:
            logits = ell_base + g_r_eff * delta_ell_r + g_c * delta_ell_c
            g_r_out = g_r_eff[:, 0]
            g_c_out = g_c[:, 0]

        gc0 = float(g_c_out[0])
        gr0 = float(g_r_out[0])
        cf0 = float(conflict[0])
        pm0 = float(ptr_mass_out[0])
        if gc0 >= 0.35:
            res_state = "calm"
            active_m = 10 if pm0 >= 0.35 else 17
        elif gr0 > 0.05 or cf0 > 0.20:
            res_state = "stressed"
            active_m = 15 if cf0 > 0.25 else 9
        else:
            res_state = "witness"
            active_m = 6

        rings = realign_orbits_to_resonance_gravity(res_state, active_mirror_id=active_m)
        telemetry = dict(
            g_r=g_r_out,
            g_c=g_c_out,
            ptr_mass=ptr_mass_out,
            conflict=conflict,
            p_fold=p_fold8,
            n_eff=n_eff,
            hopfieldSteps=h_steps,
            mirrorfieldArm=f"scale_{self.rung}_h8",
            alignmentMode=alignment_mode,
            resonanceState=res_state,
            activeMirrorId=active_m,
            mirrorRings=rings,
        )
        return state, logits, telemetry

    def forward(
        self,
        x_seq: np.ndarray,
        mode: str = "ecology",
        hopfield_steps_override: Optional[int] = None,
        alignment_mode: str = "aligned",
    ) -> np.ndarray:
        B, T = x_seq.shape
        st = self.init_state(B)
        outs = []
        for t_i in range(T):
            st, lg, _ = self.step(
                st,
                x_seq[:, t_i],
                mode=mode,
                hopfield_steps_override=hopfield_steps_override,
                alignment_mode=alignment_mode,
            )
            outs.append(lg[:, None, :])
        return np.concatenate(outs, axis=1)
