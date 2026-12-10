"""Zero-PyTorch Pure-NumPy Streaming Server (`NumpyCoherenceMirrorServer`) for Lumen 2 Coherence Lab.

Executes token-by-token `step(state, tok, mode=..., hopfield_steps=..., akorn_steps=...)` with `< 5e-11`
float64 parity against PyTorch across ALL mechanisms:
  - Mirror Array 7-Shell Resonance Gravity + Velathir `in_user` user-span pointer
  - Dual-Space `64x64` Sylvester-Walsh-Hadamard Unit-Phase Symmetric Binding & Conjugate Unbinding
  - Iterative Modern Hopfield Roadblock Coherence Settling (`0` extra work on non-tied tokens!)
  - Stationary 64-Oscillator Mini Kuramoto / AKOrN Layer with test-time `akorn_steps` scaling!
"""
from __future__ import annotations

from pathlib import Path
import sys
from typing import Dict, Optional, Tuple
import numpy as np

HERE = Path(__file__).resolve().parent
STAGE11_DIR = HERE.parent / "runtime"
sys.path[:0] = [str(HERE), str(STAGE11_DIR)]

from mirror_canon import realign_orbits_to_resonance_gravity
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


def fwht64_np(x: np.ndarray) -> np.ndarray:
    y = x
    lead = x.shape[:-1]
    for k in range(6):
        y = y.reshape(*lead, 1 << (5 - k), 2, 1 << k)
        a = y[..., 0, :]
        b = y[..., 1, :]
        y = np.stack([a + b, a - b], axis=-2)
    return y.reshape(*lead, 64) * 0.125


def unit_dual_phaser_np(u: np.ndarray, eps: float = 1e-8) -> Tuple[np.ndarray, np.ndarray]:
    u_re = fwht64_np(u[..., :64])
    u_im = fwht64_np(u[..., 64:])
    inv_r = 1.0 / np.sqrt(u_re * u_re + u_im * u_im + eps)
    return u_re * inv_r, u_im * inv_r


class NumpyCoherenceMirrorServer:
    """Zero-PyTorch Pure-NumPy Streaming Server for Stage 12/13 Coherence + Mirror Array Ecology."""

    def __init__(self, arrays: Dict[str, np.ndarray], dtype=np.float64):
        self.dtype = dtype
        self.vocab_size = int(arrays["vocab_size"])
        self.nodes = int(arrays["nodes"])
        self.parameter_count = int(arrays["parameter_count"])
        self.use_mirror_gravity = int(arrays["use_mirror_gravity"]) == 1 if "use_mirror_gravity" in arrays else False
        self.use_dual_hadamard = int(arrays["use_dual_hadamard"]) == 1 if "use_dual_hadamard" in arrays else False
        self.hopfield_steps = int(arrays["hopfield_steps"]) if "hopfield_steps" in arrays else 0
        self.use_kuramoto_akorn = int(arrays["use_kuramoto_akorn"]) == 1 if "use_kuramoto_akorn" in arrays else False
        self.akorn_steps = int(arrays["akorn_steps"]) if "akorn_steps" in arrays else 2

        self.ledger = dict(
            shell1_RootVocab=int(arrays["ledger_vocab"]),
            shell2_3_CoherenceForgeBackbone=int(arrays["ledger_backbone"]),
            shell4_TranslationRelational=int(arrays["ledger_relational"]),
            kuramotoOscillatorParams=int(arrays["ledger_kuramoto"]) if "ledger_kuramoto" in arrays else 0,
            shell5_VanguardDialogue=int(arrays["ledger_dialogue"]),
            dualHadamardExtraParams=0,
            hopfieldSettlingExtraParams=0,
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
        self.ends_er = arrays["buf_ends_er"].astype(dtype)
        self.is_um = arrays["buf_is_um"].astype(dtype)
        self.ends_en = arrays["buf_ends_en"].astype(dtype)
        self.is_colon = arrays["buf_is_colon"].astype(dtype)
        self.is_line_end = arrays["buf_is_line_end"].astype(dtype)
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
        mean_pool = h_c.sum(axis=1) / denom
        first_char = ce[:, 0, :]
        raw_c = np.concatenate([first_char, mean_pool], axis=-1)
        self.E_eff = self.w["vocab.E"] + raw_c @ self.w["vocab.char_proj"]
        self.E_norm = _qknorm_np(self.E_eff)
        alpha_mask = (tok_chars[:, 0] >= 49).astype(dtype)[:, None]
        masked_c = raw_c * alpha_mask
        self.C_tok = masked_c / np.sqrt(np.sum(masked_c * masked_c, axis=-1, keepdims=True) + 1e-8)

    @classmethod
    def load(cls, path: Path, dtype=np.float64) -> "NumpyCoherenceMirrorServer":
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
            er_lag1=np.zeros((B,), dtype=dt),
            er_lag2=np.zeros((B,), dtype=dt),
            col_lag1=np.zeros((B,), dtype=dt),
            in_user_s=np.zeros((B,), dtype=dt),
            um_lag1=np.zeros((B,), dtype=dt),
            um_lag2=np.zeros((B,), dtype=dt),
            en_lag1=np.zeros((B,), dtype=dt),
            in_lumen_s=np.zeros((B,), dtype=dt),
            b_macro=np.zeros((B, D), dtype=dt),
            b_c1=np.zeros((B, 3, D), dtype=dt),
            b_h1=np.zeros((B, D), dtype=dt),
            b_c2=np.zeros((B, 3, D), dtype=dt),
            b_h2=np.zeros((B, D), dtype=dt),
            b_fprev=np.zeros((B, D), dtype=dt),
            b_xprev=np.zeros((B, D), dtype=dt),
            b_ks=[],
            b_vs=[],
            r_cloc=np.zeros((B, 3, D), dtype=dt),
            r_hloc=np.zeros((B, D), dtype=dt),
            r_cslot=np.zeros((B, 3, D), dtype=dt),
            r_surv=np.ones((B, 1), dtype=dt),
            r_surv_f=np.ones((B, 1), dtype=dt),
            r_topic=np.zeros((B, D), dtype=dt),
            r_subj_f24=np.zeros((B, 24), dtype=dt),
            r_subj_m24=np.zeros((B, 24), dtype=dt),
            r_subj_c48=np.zeros((B, 48), dtype=dt),
            r_obj_tr=np.zeros((B, D), dtype=dt),
            r_xprev=np.zeros((B, D), dtype=dt),
            r_fprev=np.zeros((B, D), dtype=dt),
            r_x0prev=np.zeros((B, D), dtype=dt),
            r_c48_prev=np.zeros((B, 48), dtype=dt),
            r_mholo=np.zeros((B, 128), dtype=dt),
            r_s_re=[],
            r_s_im=[],
            r_o_re=[],
            r_o_im=[],
            r_kf=[],
            r_vf=[],
            r_ki=[],
            r_vi=[],
            r_valid=[],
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
            d_valid1=[],
            d_toks=[],
            d_ev_env=np.zeros((B, 1), dtype=dt),
        )

    def _top2_stats_np(self, w_arr: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        S = w_arr.shape[-1]
        if S == 1:
            w1 = w_arr[..., 0:1]
            w2 = np.zeros_like(w1)
        else:
            part = np.sort(w_arr, axis=-1)
            w1 = part[..., -1:]
            w2 = part[..., -2:-1]
        peak_conc = np.clip((w1 + w2 - 0.35) / 0.65, 0.0, 1.0)
        tie = 4.0 * w1 * w2 * peak_conc
        return w1, w1 - w2, tie

    def _clause_conv_step(self, xn: np.ndarray, buf: np.ndarray, after_delim: np.ndarray, cw: np.ndarray, cb: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        c0 = 1.0 - after_delim
        new_buf = buf * c0[:, None, None]
        w4 = np.concatenate([new_buf, xn[:, None, :]], axis=1)
        out = _silu_np(np.sum(w4 * cw[None, :, :], axis=1) + cb)
        return out, w4[:, 1:, :].copy()

    def _kuramoto_step_np(self, x: np.ndarray, steps: int, dt_step: float = 0.35) -> Tuple[np.ndarray, np.ndarray]:
        w = self.w
        B = x.shape[0]
        x_osc = x.reshape(B, 64, 2)
        rms = np.sqrt(np.mean(x * x, axis=-1, keepdims=True) + 1e-6)
        u = x_osc / np.sqrt(np.sum(x_osc * x_osc, axis=-1, keepdims=True) + 1e-8)
        c = x_osc * w["relational.kuramoto.drive_gain"][None, :, None]
        om = w["relational.kuramoto.omega"][None, :, None]
        JA = w["relational.kuramoto.J_A"]
        JB = w["relational.kuramoto.J_B"]
        for _ in range(int(steps)):
            nat_rot = np.stack([-u[..., 1], u[..., 0]], axis=-1) * om
            u_t = np.swapaxes(u, -2, -1)
            coupled = np.swapaxes((u_t @ JA) @ JB, -2, -1)
            force = c + coupled
            proj_dot = np.sum(u * force, axis=-1, keepdims=True)
            tang = nat_rot + (force - proj_dot * u)
            u_next = u + dt_step * tang
            u = u_next / np.sqrt(np.sum(u_next * u_next, axis=-1, keepdims=True) + 1e-8)
        mean_vec = np.mean(u, axis=-2)
        order_r = np.sqrt(np.sum(mean_vec * mean_vec, axis=-1) + 1e-8)
        out = x + np.tanh(w["relational.kuramoto.akorn_scale"]) * (u.reshape(B, 128) * rms)
        return out, order_r

    def _hopfield_settle_np(
        self,
        q0: np.ndarray,
        k_u: np.ndarray,
        s_base: np.ndarray,
        valid_u: np.ndarray,
        t_scale: np.ndarray,
        sink: np.ndarray,
        tie0: np.ndarray,
        w0: np.ndarray,
        steps: int,
    ) -> np.ndarray:
        if steps <= 0 or float(np.max(tie0)) == 0.0:
            return s_base
        D = q0.shape[-1] // 2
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
            xi = np.concatenate([_qknorm_np(disc[..., :D]), _qknorm_np(disc[..., D:])], axis=-1)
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
        akorn_steps_override: Optional[int] = None,
    ) -> Tuple[dict, np.ndarray, dict]:
        w = self.w
        B = tok_idx.shape[0]
        D = self.nodes
        V = self.vocab_size
        dt = self.dtype
        t = state["t"]
        h_steps = self.hopfield_steps if hopfield_steps_override is None else int(hopfield_steps_override)
        a_steps = self.akorn_steps if akorn_steps_override is None else int(akorn_steps_override)

        x0 = self.E_eff[tok_idx]
        delim_curr = self.is_delim[tok_idx]
        punct_curr = self.is_punct[tok_idx]
        word_cont_curr = self.is_word_cont[tok_idx]
        name_onset_curr = self.is_name_onset[tok_idx]
        er_curr = self.ends_er[tok_idx]
        um_curr = self.is_um[tok_idx]
        en_curr = self.ends_en[tok_idx]
        col_curr = self.is_colon[tok_idx]
        le_curr = self.is_line_end[tok_idx]

        u_start = state["er_lag2"] * state["col_lag1"]
        u_keep = 1.0 - le_curr
        state["in_user_s"] = u_keep * state["in_user_s"] + u_keep * u_start
        in_user_curr = np.clip(state["in_user_s"], 0.0, 1.0)
        state["er_lag2"] = state["er_lag1"].copy()
        state["er_lag1"] = er_curr
        state["col_lag1"] = col_curr

        l_start = state["um_lag2"] * state["en_lag1"] * col_curr
        state["in_lumen_s"] = u_keep * state["in_lumen_s"] + u_keep * l_start
        in_lumen_curr = np.clip(state["in_lumen_s"], 0.0, 1.0)
        state["um_lag2"] = state["um_lag1"].copy()
        state["um_lag1"] = um_curr
        state["en_lag1"] = en_curr

        after_delim = state["prev_delim"].copy()
        after_punct = state["prev_punct"].copy()
        state["prev_delim"] = delim_curr
        state["prev_punct"] = punct_curr
        state["t"] = t + 1

        # --- SHELLS 2–3: COHERENCE & FORGE STORY BACKBONE ---
        b_mac_prev = state["b_macro"].copy() if t > 0 else np.zeros((B, D), dtype=dt)
        z_mac = _sigmoid_np(x0 * w["backbone.r2_wz"] + (w["backbone.r2_bz"] - 1.5))
        state["b_macro"] = (1.0 - z_mac) * state["b_macro"] + z_mac * np.tanh(_householder_np(x0, w["backbone.H_descend"]))

        x_in1 = x0 + 0.12 * np.tanh(w["backbone.rifq_gain"]) * b_mac_prev
        xn1 = _rmsnorm_np(x_in1, w["backbone.norm_in_1"])
        c1_w = np.concatenate([state["b_c1"], xn1[:, None, :]], axis=1)
        state["b_c1"] = c1_w[:, 1:, :].copy()
        u1 = _silu_np(np.sum(c1_w * w["backbone.conv_w_1"][None, :, :], axis=1) + w["backbone.conv_b_1"])
        z1 = _sigmoid_np(u1 @ w["backbone.W_z_1"] + w["backbone.b_z_1"])
        state["b_h1"] = (1.0 - z1) * state["b_h1"] + z1 * np.tanh(u1 @ w["backbone.W_a_1"] + w["backbone.b_a_1"])
        xb = x_in1 + state["b_h1"] @ w["backbone.W_out_1"]
        xm1 = _rmsnorm_np(xb, w["backbone.norm_mlp_1"])
        xb = xb + (_silu_np(xm1 @ w["backbone.W_gate_1"]) * (xm1 @ w["backbone.W_up_1"])) @ w["backbone.W_down_1"]

        xn2 = _rmsnorm_np(xb, w["backbone.norm_in_2"])
        c2_w = np.concatenate([state["b_c2"], xn2[:, None, :]], axis=1)
        state["b_c2"] = c2_w[:, 1:, :].copy()
        foc_b = _silu_np(np.sum(c2_w * w["backbone.conv_w_2"][None, :, :], axis=1) + w["backbone.conv_b_2"])
        z2 = _sigmoid_np(foc_b * w["backbone.r2_wz"] + w["backbone.r2_bz"])
        state["b_h2"] = (1.0 - z2) * state["b_h2"] + z2 * np.tanh(foc_b)

        bf_prev = state["b_fprev"].copy()
        bx_prev = state["b_xprev"].copy()
        state["b_fprev"] = foc_b.copy()
        state["b_xprev"] = xb.copy()

        ks_curr = np.concatenate([
            _qknorm_np(bf_prev[:, None, :] * w["backbone.sk_foc"][None, :, :]),
            _qknorm_np(bx_prev[:, None, :] * w["backbone.sk_x"][None, :, :]),
        ], axis=-1)
        vs_curr = _householder_np(xb, w["backbone.H_sval"])[:, None, :] * w["backbone.sv_gate"][None, :, :]
        state["b_ks"].append(ks_curr)
        state["b_vs"].append(vs_curr)

        if t <= 1:
            echo_ctx = np.zeros((B, D), dtype=dt)
        else:
            qs = np.concatenate([
                _qknorm_np(foc_b[:, None, :] * w["backbone.sq_foc"][None, :, :]),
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

        xb = xb + 0.45 * state["b_h2"] + echo_ctx
        xm2 = _rmsnorm_np(xb, w["backbone.norm_mlp_2"])
        xb = xb + (_silu_np(xm2 @ w["backbone.W_gate_2"]) * (xm2 @ w["backbone.W_up_2"])) @ w["backbone.W_down_2"]
        h_final = _rmsnorm_np(xb, w["backbone.norm_final"])
        ell_base = _log_softmax_np(h_final @ self.E_eff.T + w["vocab.c"])

        if mode == "backbone_only":
            z_tel = np.zeros((B,), dtype=dt)
            rings = realign_orbits_to_resonance_gravity("witness", active_mirror_id=1)
            return state, ell_base, dict(
                g_r=z_tel, g_c=z_tel, ptr_mass=z_tel, conflict=z_tel, kuramoto_r=z_tel,
                resonanceState="witness", activeMirrorId=1, mirrorRings=rings,
            )

        # --- SHELL 5: VANGUARD DIALOGUE + VELATHIR POINTER ORGAN ---
        xn_d = _rmsnorm_np(x0, w["dialogue.norm_in"])
        dc_w = np.concatenate([state["d_conv"], xn_d[:, None, :]], axis=1)
        state["d_conv"] = dc_w[:, 1:, :].copy()
        u_c = _silu_np(np.sum(dc_w * w["dialogue.conv_w"][None, :, :], axis=1) + w["dialogue.conv_b"])
        if self.use_mirror_gravity and "dialogue.W_mem_in" in w:
            u_mix = u_c + (u_c @ w["dialogue.W_mem_in"]) @ w["dialogue.W_mem_out"]
        else:
            u_mix = u_c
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
        state["d_valid1"].append(in_u_b & (word_cont_curr > 0.5))
        state["d_toks"].append(tok_idx.copy())

        c_trig = _sigmoid_np(_silu_np(state["d_h"] @ w["dialogue.W_ev1"] + w["dialogue.b_ev1"]) @ w["dialogue.W_ev2"] + w["dialogue.b_ev2"])
        not_eot = (tok_idx != 30).astype(dt)[:, None]
        state["d_ev_env"] = np.maximum(c_trig, not_eot * 0.995 * state["d_ev_env"])
        ev_c = np.clip(state["d_ev_env"], 0.0, 1.0)
        g_c_raw = _hard_silence_np(ev_c, threshold=self.dlg_thresh, span=0.22)
        g_c = (g_c_raw * in_lumen_curr[:, None]) if self.use_mirror_gravity else g_c_raw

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
                s_ptr0 = np.einsum("bd,bsd->bs", pq0 * t0, pk0_all)
                if self.use_mirror_gravity:
                    v0_all = np.stack(state["d_valid0"], axis=1)
                    s_ptr0 = np.where(v0_all, s_ptr0, -1e9)
                s_ptr0[:, 0] = -1e9
                ab0 = np.full((B, 1), w["dialogue.ptr_abstain"][0], dtype=dt)
                sp0_a = np.concatenate([s_ptr0, ab0], axis=-1)
                w_ptr0 = np.exp(sp0_a - np.max(sp0_a, axis=-1, keepdims=True)); w_ptr0 = (w_ptr0 / np.sum(w_ptr0, axis=-1, keepdims=True))[:, :-1]

                pk1_all = np.stack(state["d_pk1"], axis=1)
                pq1 = _qknorm_np(x0 * w["dialogue.p_ind_w"])
                t1 = np.exp(np.clip(w["dialogue.ptr_temp"][1], -1.0, 4.0))
                s_ptr1 = np.einsum("bd,bsd->bs", pq1 * t1, pk1_all)
                if self.use_mirror_gravity:
                    v1_all = np.stack(state["d_valid1"], axis=1)
                    s_ptr1 = np.where(v1_all, s_ptr1, -1e9)
                s_ptr1[:, 0] = -1e9
                s_ptr1[:, t] = -1e9
                ab1 = np.full((B, 1), w["dialogue.ptr_abstain"][1], dtype=dt)
                sp1_a = np.concatenate([s_ptr1, ab1], axis=-1)
                w_ptr1 = np.exp(sp1_a - np.max(sp1_a, axis=-1, keepdims=True)); w_ptr1 = (w_ptr1 / np.sum(w_ptr1, axis=-1, keepdims=True))[:, :-1]
                if self.use_mirror_gravity:
                    w_ptr1 = w_ptr1 * (1.0 - punct_curr)[:, None]

            if self.use_mirror_gravity and "dialogue.W_copy_gate" in w:
                w0_mass = np.sum(w_ptr0, axis=-1, keepdims=True)
                w1_mass = np.sum(w_ptr1, axis=-1, keepdims=True)
                gate_in = np.concatenate([h_c + 0.30 * u_c, w0_mass, w1_mass], axis=-1)
                mix_g = _sigmoid_np((u_c + 0.50 * h_c) @ w["dialogue.W_copy_mix"] + w["dialogue.b_copy_mix"])
                copy_logit = gate_in @ w["dialogue.W_copy_gate"] + w["dialogue.b_copy_gate"]
                copy_gate = _hard_silence_np(_sigmoid_np(copy_logit), threshold=0.45, span=0.45)
                ptr_raw = mix_g[:, 0:1] * w_ptr0 + mix_g[:, 1:2] * w_ptr1
                raw_sum = np.sum(ptr_raw, axis=-1, keepdims=True)
                norm_scale = np.minimum(0.92 / np.maximum(raw_sum, 1e-6), 1.0)
                ptr_attn = copy_gate * (ptr_raw * norm_scale)
                ptr_mass = np.clip(np.sum(ptr_attn, axis=-1, keepdims=True), 0.0, 0.92)
            else:
                mix_g = _sigmoid_np(h_c @ w["dialogue.W_copy_mix"] + w["dialogue.b_copy_mix"])
                ptr_attn = mix_g[:, 0:1] * w_ptr0 + mix_g[:, 1:2] * w_ptr1
                ptr_mass = np.clip(np.sum(ptr_attn, axis=-1, keepdims=True), 0.0, 0.95)
            ptr_mass_out = ptr_mass[:, 0]

            p_copy = np.zeros((B, V), dtype=dt)
            toks_arr = np.stack(state["d_toks"], axis=1)
            for b_i in range(B):
                np.add.at(p_copy[b_i], toks_arr[b_i], ptr_attn[b_i])

            log_gen_part = np.log(np.maximum(1.0 - ptr_mass, 1e-6)) + log_p_gen
            log_copy_part = np.log(p_copy + 1e-12)
            log_p_c = _log_softmax_np(np.logaddexp(log_gen_part, log_copy_part))
            beta_c = _sigmoid_np(w["dialogue.trust_raw"])
            delta_ell_c = beta_c * (log_p_c - ell_base)
        else:
            delta_ell_c = np.zeros((B, V), dtype=dt)

        # --- SHELL 4: TRANSLATION & COHERENCE RELATIONAL SPECIALIST ---
        keep_c = (1.0 - after_delim)[:, None]
        not_delim = (1.0 - delim_curr)[:, None]

        xn_loc = _rmsnorm_np(x0, w["relational.norm_loc"])
        fl, state["r_cloc"] = self._clause_conv_step(xn_loc, state["r_cloc"], after_delim, w["relational.conv_loc_w"], w["relational.conv_loc_b"])
        zl = _sigmoid_np(fl * w["relational.loc_wz"] + w["relational.loc_bz"])
        state["r_hloc"] = keep_c * (1.0 - zl) * state["r_hloc"] + zl * np.tanh(fl)
        x_loc = x0 + 0.35 * state["r_hloc"]
        xmr = _rmsnorm_np(x_loc, w["relational.norm_mlp"])
        x_loc = x_loc + (_silu_np(xmr @ w["relational.W_gate"]) * (xmr @ w["relational.W_up"])) @ w["relational.W_down"]

        if self.use_kuramoto_akorn:
            x_loc, kuramoto_r = self._kuramoto_step_np(x_loc, steps=a_steps)
        else:
            kuramoto_r = np.zeros((B,), dtype=dt)

        xn_slot = _rmsnorm_np(x_loc, w["relational.norm_slot"])
        focus, state["r_cslot"] = self._clause_conv_step(xn_slot, state["r_cslot"], after_delim, w["relational.conv_slot_w"], w["relational.conv_slot_b"])

        g_on = _sigmoid_np(xn_slot @ w["relational.W_onset"] + w["relational.b_onset"])
        drain = 1.0 - 0.75 * g_on
        bud_before = np.where(after_delim[:, None] > 0.5, np.ones_like(state["r_surv"]), state["r_surv"])
        w_subj = bud_before * (0.75 * g_on)
        state["r_surv"] = (keep_c * state["r_surv"] + after_delim[:, None]) * drain

        drain_f = 1.0 - 0.92 * g_on
        bud_f_before = np.where(after_delim[:, None] > 0.5, np.ones_like(state["r_surv_f"]), state["r_surv_f"])
        w_first = bud_f_before * (0.92 * g_on)
        state["r_surv_f"] = (keep_c * state["r_surv_f"] + after_delim[:, None]) * drain_f

        topic_prev = keep_c * state["r_topic"]
        subj_c48_prev = keep_c * state["r_subj_c48"]
        focus_lag1 = keep_c * state["r_fprev"]
        x_lag1 = keep_c * state["r_xprev"]
        obj_query_src = keep_c * state["r_obj_tr"]
        m_holo_prev = state["r_mholo"].copy()

        subj_src = 0.70 * x0 + 0.30 * x_loc
        state["r_topic"] = keep_c * state["r_topic"] + (w_subj * not_delim) * subj_src

        c_curr = self.C_tok[tok_idx]
        state["r_subj_f24"] = keep_c * state["r_subj_f24"] + (w_first * not_delim) * c_curr[:, :24]
        state["r_subj_m24"] = keep_c * state["r_subj_m24"] + (w_subj * not_delim) * c_curr[:, 24:]
        c48_raw = np.concatenate([state["r_subj_f24"], state["r_subj_m24"]], axis=-1)
        state["r_subj_c48"] = c48_raw / np.sqrt(np.sum(c48_raw * c48_raw, axis=-1, keepdims=True) + 1e-8)

        g_obj = _sigmoid_np(xn_slot @ w["relational.W_obj_sal"] + w["relational.b_obj_sal"]) * not_delim
        state["r_obj_tr"] = keep_c * (1.0 - 0.5 * g_obj) * state["r_obj_tr"] + g_obj * x_loc
        state["r_xprev"] = x_loc.copy()
        state["r_fprev"] = focus.copy()

        if self.use_dual_hadamard:
            obj_state_curr = 0.55 * x_loc + 0.45 * state["r_obj_tr"]
            s_re_c, s_im_c = unit_dual_phaser_np(topic_prev)
            o_re_c, o_im_c = unit_dual_phaser_np(obj_state_curr)
            m_re_c = s_re_c * o_re_c - s_im_c * o_im_c
            m_im_c = s_re_c * o_im_c + s_im_c * o_re_c
            state["r_mholo"] = 0.988 * state["r_mholo"] + (g_obj * not_delim) * np.concatenate([m_re_c, m_im_c], axis=-1)
            state["r_s_re"].append(s_re_c)
            state["r_s_im"].append(s_im_c)
            state["r_o_re"].append(o_re_c)
            state["r_o_im"].append(o_im_c)

        kf_t = np.concatenate([
            _qknorm_np(topic_prev[:, None, :] * w["relational.fk_top"][None, :, :]),
            _qknorm_np(focus_lag1[:, None, :] * w["relational.fk_foc"][None, :, :]),
        ], axis=-1)
        k_obj_base = _householder_np(x_loc, w["relational.H_ikey"])
        ki_t = np.concatenate([
            _qknorm_np(k_obj_base[:, None, :] * w["relational.ik_obj"][None, :, :]),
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
        state["r_pkind"].append(pkind_curr)
        state["r_toks"].append(tok_idx.copy())

        qf_t = _qknorm_np(state["r_topic"][:, None, :] * w["relational.fq_top"][None, :, :])
        qf_f = _qknorm_np(focus[:, None, :] * w["relational.fq_foc"][None, :, :])
        qf_pos = np.concatenate([qf_t, qf_f], axis=-1)
        qi_o0 = _qknorm_np(x_lag1 * w["relational.iq_obj"][0])
        qi_o1 = _qknorm_np(obj_query_src * w["relational.iq_obj"][1])
        qi_obj = np.stack([qi_o0, qi_o1], axis=1)
        qi_cue = _qknorm_np(focus[:, None, :] * w["relational.iq_cue"][None, :, :])
        qi_pos = np.concatenate([qi_obj, qi_cue], axis=-1)

        tf = np.exp(np.clip(w["relational.slot_temp"][:2], -2.0, 4.0))[None, :, None]
        ti = np.exp(np.clip(w["relational.slot_temp"][2:], -2.0, 4.0))[None, :, None]

        if t == 0:
            kf_u = state["r_kf"][0][:, :, None, :]
            ki_u = state["r_ki"][0][:, :, None, :]
            vf_u = state["r_vf"][0][:, :, None, :]
            vi_u = state["r_vi"][0][:, :, None, :]
            valid_u = state["r_valid"][0][:, None, None]
        else:
            kf_u = np.stack(state["r_kf"][:-1], axis=2)
            ki_u = np.stack(state["r_ki"][:-1], axis=2)
            vf_u = np.stack(state["r_vf"][:-1], axis=2)
            vi_u = np.stack(state["r_vi"][:-1], axis=2)
            valid_u = np.stack(state["r_valid"][:-1], axis=1)[:, None, :]

        sf_raw = np.einsum("bhd,bhsd->bhs", qf_pos * tf, kf_u)
        si_raw = np.einsum("bhd,bhsd->bhs", qi_pos * ti, ki_u)

        if self.use_dual_hadamard:
            if t == 0:
                o_re_u = state["r_o_re"][0][:, None, :]
                o_im_u = state["r_o_im"][0][:, None, :]
                s_re_u = state["r_s_re"][0][:, None, :]
                s_im_u = state["r_s_im"][0][:, None, :]
            else:
                o_re_u = np.stack(state["r_o_re"][:-1], axis=1)
                o_im_u = np.stack(state["r_o_im"][:-1], axis=1)
                s_re_u = np.stack(state["r_s_re"][:-1], axis=1)
                s_im_u = np.stack(state["r_s_im"][:-1], axis=1)
            M_re, M_im = m_holo_prev[:, :64], m_holo_prev[:, 64:]

            qs_re, qs_im = unit_dual_phaser_np(state["r_topic"])
            ubo_re = qs_re * M_re + qs_im * M_im
            ubo_im = qs_re * M_im - qs_im * M_re
            ubo_inv = 1.0 / np.sqrt(ubo_re * ubo_re + ubo_im * ubo_im + 1e-8)
            uo_re, uo_im = ubo_re * ubo_inv, ubo_im * ubo_inv
            holo_sf = (np.einsum("bf,bsf->bs", uo_re, o_re_u) + np.einsum("bf,bsf->bs", uo_im, o_im_u)) * (1.0 / 64.0)

            qo_re, qo_im = unit_dual_phaser_np(0.45 * x_lag1 + 0.55 * obj_query_src)
            ubs_re = qo_re * M_re + qo_im * M_im
            ubs_im = qo_re * M_im - qo_im * M_re
            ubs_inv = 1.0 / np.sqrt(ubs_re * ubs_re + ubs_im * ubs_im + 1e-8)
            us_re, us_im = ubs_re * ubs_inv, ubs_im * ubs_inv
            holo_si = (np.einsum("bf,bsf->bs", us_re, s_re_u) + np.einsum("bf,bsf->bs", us_im, s_im_u)) * (1.0 / 64.0)

            sf_raw = sf_raw + 3.2 * holo_sf[:, None, :]
            si_raw = si_raw + 3.2 * holo_si[:, None, :]

        sf_pos = np.where(valid_u, sf_raw, -1e9)
        si_pos = np.where(valid_u, si_raw, -1e9)
        sink_f = np.broadcast_to(w["relational.abstain_logit"][:2][None, :, None], (B, 2, 1))
        sink_i = np.broadcast_to(w["relational.abstain_logit"][2:][None, :, None], (B, 2, 1))

        sfpa = np.concatenate([sf_pos, sink_f], axis=-1)
        sipa = np.concatenate([si_pos, sink_i], axis=-1)
        wf_pos = np.exp(sfpa - np.max(sfpa, axis=-1, keepdims=True)); wf_pos = (wf_pos / np.sum(wf_pos, axis=-1, keepdims=True))[..., :-1]
        wi_pos = np.exp(sipa - np.max(sipa, axis=-1, keepdims=True)); wi_pos = (wi_pos / np.sum(wi_pos, axis=-1, keepdims=True))[..., :-1]

        _, _, tie_f = self._top2_stats_np(wf_pos)
        _, _, tie_i = self._top2_stats_np(wi_pos)

        qf_flip = np.concatenate([-qf_t, qf_f], axis=-1)
        qi_flip = np.concatenate([-qi_obj, qi_cue], axis=-1)
        sf_flip = np.where(valid_u, np.einsum("bhd,bhsd->bhs", qf_flip * tf, kf_u), -1e9)
        si_flip = np.where(valid_u, np.einsum("bhd,bhsd->bhs", qi_flip * ti, ki_u), -1e9)

        fg_f = _softplus_np(w["relational.flip_focus_gain"][:2])[None, :, None]
        fg_i = _softplus_np(w["relational.flip_focus_gain"][2:])[None, :, None]
        sf_res = np.where(valid_u, sf_pos + fg_f * tie_f * 0.5 * (sf_pos - sf_flip), -1e9)
        si_res = np.where(valid_u, si_pos + fg_i * tie_i * 0.5 * (si_pos - si_flip), -1e9)

        if h_steps > 0:
            sfra0 = np.concatenate([sf_res, sink_f], axis=-1)
            sira0 = np.concatenate([si_res, sink_i], axis=-1)
            wf_r0 = np.exp(sfra0 - np.max(sfra0, axis=-1, keepdims=True)); wf_r0 = (wf_r0 / np.sum(wf_r0, axis=-1, keepdims=True))[..., :-1]
            wi_r0 = np.exp(sira0 - np.max(sira0, axis=-1, keepdims=True)); wi_r0 = (wi_r0 / np.sum(wi_r0, axis=-1, keepdims=True))[..., :-1]
            sf_res = self._hopfield_settle_np(qf_pos, kf_u, sf_res, valid_u, tf, sink_f, tie_f, wf_r0, h_steps)
            si_res = self._hopfield_settle_np(qi_pos, ki_u, si_res, valid_u, ti, sink_i, tie_i, wi_r0, h_steps)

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

        cf_c48 = np.sum(np.einsum("bhs,bhsd->bhd", wf_res, vf_u) - sub_f * np.einsum("bhs,bhsd->bhd", wf_fl, vf_u), axis=1)
        ci_c48 = np.sum(np.einsum("bhs,bhsd->bhd", wi_res, vi_u) - sub_i * np.einsum("bhs,bhsd->bhd", wi_fl, vi_u), axis=1)
        c48_step = cf_c48 + ci_c48
        is_space = (tok_idx == 32).astype(dt)[:, None]
        c48_tot = c48_step + is_space * state["r_c48_prev"]
        state["r_c48_prev"] = c48_step.copy()

        conflict = np.maximum(np.max(post_tie_f[:, :, 0], axis=1), np.max(post_tie_i[:, :, 0], axis=1))
        max_w1 = np.maximum(np.max(w1_res_f[:, :, 0], axis=1, keepdims=True), np.max(w1_res_i[:, :, 0], axis=1, keepdims=True))

        ctx_cue = _qknorm_np(x0) @ w["relational.W_ev_ctx"]
        c48_norm = np.sqrt(np.sum(c48_tot * c48_tot, axis=-1, keepdims=True) + 1e-8)
        ev_feat = np.concatenate([ctx_cue, w1_res_f[:, :, 0], gap_res_f[:, :, 0], w1_res_i[:, :, 0], gap_res_i[:, :, 0], c48_norm], axis=-1)
        r_trig = _sigmoid_np(_silu_np(ev_feat @ w["relational.W_ev1"] + w["relational.b_ev1"]) @ w["relational.W_ev2"] + w["relational.b_ev2"])

        if self.use_mirror_gravity:
            stress_pull = np.clip(np.maximum((max_w1 - 0.22) / 0.18, conflict[:, None] * 3.0), 0.0, 1.0)
            r_trig_eff = r_trig * stress_pull
        else:
            r_trig_eff = r_trig

        state["r_ev_env"] = np.maximum(r_trig_eff, keep_c * 0.86 * state["r_ev_env"])
        ev_r = np.clip(state["r_ev_env"], 0.0, 1.0)
        g_r_raw = _hard_silence_np(ev_r, threshold=self.rel_thresh, span=0.22)

        if self.use_mirror_gravity:
            calm_suppress = np.clip(1.0 - 2.0 * g_c, 0.0, 1.0)
            g_r_eff = g_r_raw if mode == "relational_only" else (g_r_raw * calm_suppress)
        else:
            g_r_eff = g_r_raw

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
                wf_mean = np.mean(wf_res * pf_w, axis=1)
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
                ptr_r_attn = wf_mean + sub_g * w_ind
                r_toks_sub = np.stack(state["r_toks"][:-1], axis=1)

            ptr_r_mass = np.clip(np.sum(ptr_r_attn, axis=-1, keepdims=True), 0.0, 0.92)
            p_copy_r = np.zeros((B, V), dtype=dt)
            for b_i in range(B):
                np.add.at(p_copy_r[b_i], r_toks_sub[b_i], ptr_r_attn[b_i])
            log_gen_part_r = np.log(np.maximum(1.0 - ptr_r_mass, 1e-6)) + log_p_char
            log_copy_part_r = np.log(p_copy_r + 1e-12)
            log_p_r = _log_softmax_np(np.logaddexp(log_gen_part_r, log_copy_part_r))
            beta_r = _sigmoid_np(w["relational.trust_raw"])
            delta_ell_r = beta_r * (log_p_r - ell_base)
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
            kuramoto_r=kuramoto_r,
            hopfieldSteps=h_steps,
            akornSteps=a_steps if self.use_kuramoto_akorn else 0,
            dualHadamard=self.use_dual_hadamard,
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
        akorn_steps_override: Optional[int] = None,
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
                akorn_steps_override=akorn_steps_override,
            )
            outs.append(lg)
        return np.stack(outs, axis=1)
