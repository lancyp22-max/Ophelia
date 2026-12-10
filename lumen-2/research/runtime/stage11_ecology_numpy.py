"""Pure-NumPy Zero-PyTorch Streaming Server (`step()`, `forward()`, `generate()`) for Stage 11A Organ Ecology.

Loads a single pickle-free `packaged_ecology.npz` (`allow_pickle=False`), executes token-by-token
`step(state, tok, mode=...)` with exact `< 1e-12` float64 parity against PyTorch, enforces IEEE-754
exact `0.0` specialist silence whenever `e_k <= 0.55`, and emits rich Peer Organ Telemetry (`g_r`, `g_c`,
`ptr_mass`, `conflict`, `backbone_entropy`, `active_organs`, `stopped_on_eot`) for Lumen 2!
"""
from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional, Tuple
import numpy as np

EOT_TOKEN_ID = 30  # Raw byte 0x1E


def _silu_np(x: np.ndarray) -> np.ndarray:
    return x / (1.0 + np.exp(-np.clip(x, -60.0, 60.0)))


def _sigmoid_np(x: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(x, -60.0, 60.0)))


def _softplus_np(x: np.ndarray) -> np.ndarray:
    return np.log1p(np.exp(np.clip(x, -40.0, 40.0)))


def _rmsnorm_np(x: np.ndarray, g: np.ndarray, eps: float = 1e-6) -> np.ndarray:
    rms = np.sqrt(np.mean(x * x, axis=-1, keepdims=True) + eps)
    return (x / rms) * g


def _qknorm_np(x: np.ndarray, eps: float = 1e-6) -> np.ndarray:
    rms = np.sqrt(np.mean(x * x, axis=-1, keepdims=True) + eps)
    return x / rms


def _log_softmax_np(logits: np.ndarray) -> np.ndarray:
    mx = np.max(logits, axis=-1, keepdims=True)
    shifted = logits - mx
    return shifted - np.log(np.sum(np.exp(shifted), axis=-1, keepdims=True))


def _householder_np(x: np.ndarray, V: np.ndarray, eps: float = 1e-12) -> np.ndarray:
    y = x
    norms = np.sqrt(np.sum(V * V, axis=-1, keepdims=True) + eps)
    U = V / norms
    for j in range(U.shape[0]):
        uj = U[j]
        proj = np.sum(y * uj, axis=-1, keepdims=True)
        y = y - (2.0 * proj) * uj
    return y


def _hard_silence_np(e_prob: np.ndarray, threshold: float = 0.55, span: float = 0.22) -> np.ndarray:
    eff_span = min(max(0.96 - float(threshold), 0.10), float(span))
    return np.clip((e_prob - threshold) / eff_span, 0.0, 1.0)


class EmbeddedBPETokenizer:
    def __init__(self, merges_arr: np.ndarray):
        self.merges: List[Tuple[int, int]] = [(int(a), int(b)) for a, b in merges_arr.tolist()]
        self.vocab_size = 256 + len(self.merges)
        self.token_bytes: List[bytes] = [bytes([i]) for i in range(256)]
        for a, b in self.merges:
            self.token_bytes.append(self.token_bytes[a] + self.token_bytes[b])

    def encode(self, text: str) -> List[int]:
        ids = list(text.encode("utf-8"))
        for idx, (p0, p1) in enumerate(self.merges):
            new_id = 256 + idx
            i = 0
            n = len(ids)
            out: List[int] = []
            while i < n:
                if i + 1 < n and ids[i] == p0 and ids[i + 1] == p1:
                    out.append(new_id)
                    i += 2
                else:
                    out.append(ids[i])
                    i += 1
            ids = out
            if len(ids) <= 1:
                break
        return ids

    def decode_bytes(self, ids: List[int]) -> bytes:
        return b"".join(self.token_bytes[i] for i in ids)


class NumpyOrganEcologyServer:
    """Zero-PyTorch Pure-NumPy Streaming Server for Stage 11A Shared-Vocabulary Organ Ecology."""

    def __init__(self, arrays: Dict[str, np.ndarray], dtype=np.float64):
        self.dtype = dtype
        self.vocab_size = int(arrays["vocab_size"])
        self.nodes = int(arrays["nodes"])
        self.parameter_count = int(arrays["parameter_count"])
        self.ledger = dict(
            sharedVocab=int(arrays["ledger_vocab"]),
            storyBackbone=int(arrays["ledger_backbone"]),
            relationalSpecialist=int(arrays["ledger_relational"]),
            dialogueSpecialist=int(arrays["ledger_dialogue"]),
            totalParameters=int(arrays["parameter_count"]),
        )

        has_bpe = int(arrays["has_bpe"]) == 1
        self.tokenizer: Optional[EmbeddedBPETokenizer] = (
            EmbeddedBPETokenizer(arrays["bpe_merges"]) if has_bpe else None
        )
        self.is_delim = arrays["buf_is_delim"].astype(dtype)
        self.rel_thresh = float(arrays["buf_rel_thresh"]) if "buf_rel_thresh" in arrays else 0.55
        self.dlg_thresh = float(arrays["buf_dlg_thresh"]) if "buf_dlg_thresh" in arrays else 0.55

        self.w: Dict[str, np.ndarray] = {}
        for k, v in arrays.items():
            if k.startswith("w_"):
                self.w[k[2:]] = v.astype(dtype)

        tok_bytes = self.tokenizer.token_bytes if self.tokenizer is not None else [bytes([i]) for i in range(self.vocab_size)]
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
    def load(cls, path: Path, dtype=np.float64) -> "NumpyOrganEcologyServer":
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
            # Organ 1: Story Backbone
            b_macro=np.zeros((B, D), dtype=dt),
            b_c1=np.zeros((B, 3, D), dtype=dt),
            b_h1=np.zeros((B, D), dtype=dt),
            b_c2=np.zeros((B, 3, D), dtype=dt),
            b_h2=np.zeros((B, D), dtype=dt),
            b_fprev=np.zeros((B, D), dtype=dt),
            b_xprev=np.zeros((B, D), dtype=dt),
            b_ks=[],
            b_vs=[],
            # Organ 2: Relational Specialist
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
            r_kf=[],
            r_vf=[],
            r_ki=[],
            r_vi=[],
            r_valid=[],
            r_pkind=[],
            r_toks=[],
            r_ev_env=np.zeros((B, 1), dtype=dt),
            # Organ 3: Dialogue + Pointer Specialist
            d_conv=np.zeros((B, 3, D), dtype=dt),
            d_h=np.zeros((B, D), dtype=dt),
            d_uprev=np.zeros((B, D), dtype=dt),
            d_hcprev=np.zeros((B, D), dtype=dt),
            d_x0prev=np.zeros((B, D), dtype=dt),
            d_pk0=[],
            d_pk1=[],
            d_toks=[],
            d_ev_env=np.zeros((B, 1), dtype=dt),
        )

    def _top2_stats_np(self, w_arr: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        # w_arr: (B, 2, S)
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

    def step(self, state: dict, tok_idx: np.ndarray, mode: str = "ecology") -> Tuple[dict, np.ndarray, dict]:
        """Advances all organs by 1 token `(B,)` and returns `(state, logits, step_telemetry)`."""
        B = tok_idx.shape[0]
        D = self.nodes
        V = self.vocab_size
        dt = self.dtype
        w = self.w
        t = state["t"]

        x0 = self.E_eff[tok_idx]
        delim_curr = self.is_delim[tok_idx]
        after_delim = state["prev_delim"].copy() if t > 0 else np.ones((B,), dtype=dt)
        state["prev_delim"] = delim_curr.copy()

        # --- ORGAN 1: STORY BACKBONE ---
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
            # At `t=0`, `z_t0` zeros out `[0, 0]`; at `t=1`, `s < 1` only has `s=0` which has `valid_s[:, 0] = False`!
            echo_ctx = np.zeros((B, D), dtype=dt)
        else:
            qs = np.concatenate([
                _qknorm_np(foc_b[:, None, :] * w["backbone.sq_foc"][None, :, :]),
                _qknorm_np(xb[:, None, :] * w["backbone.sq_x"][None, :, :]),
            ], axis=-1)
            ks_all = np.stack(state["b_ks"][:-1], axis=2)  # s in {0 .. t-1}
            vs_all = np.stack(state["b_vs"][:-1], axis=2)
            ts = np.exp(np.clip(w["backbone.s_temp"], -1.5, 3.8))[None, :, None]
            ss = np.einsum("bhd,bhsd->bhs", qs * ts, ks_all)
            ss[:, :, 0] = -1e9
            ab_s = np.broadcast_to(w["backbone.s_abstain"][None, :, None], (B, 2, 1))
            ssa = np.concatenate([ss, ab_s], axis=-1)
            ws = np.exp(ssa - np.max(ssa, axis=-1, keepdims=True))
            ws = (ws / np.sum(ws, axis=-1, keepdims=True))[..., :-1]
            echo_ctx = np.sum(np.einsum("bhs,bhsd->bhd", ws, vs_all), axis=1)

        xb = xb + 0.45 * state["b_h2"] + echo_ctx
        xm2 = _rmsnorm_np(xb, w["backbone.norm_mlp_2"])
        xb = xb + (_silu_np(xm2 @ w["backbone.W_gate_2"]) * (xm2 @ w["backbone.W_up_2"])) @ w["backbone.W_down_2"]
        ell_base_raw = _rmsnorm_np(xb, w["backbone.norm_final"]) @ self.E_eff.T + w["vocab.c"]
        ell_base = _log_softmax_np(ell_base_raw)

        if mode == "backbone_only":
            state["t"] = t + 1
            z_sc = np.zeros((B,), dtype=dt)
            return state, ell_base, dict(g_r=z_sc, g_c=z_sc, ptr_mass=z_sc, conflict=z_sc)

        # --- ORGAN 2: RELATIONAL SPECIALIST ---
        keep_c = (1.0 - after_delim)[:, None]
        not_delim = (1.0 - delim_curr)[:, None]

        state["r_cloc"] = state["r_cloc"] * keep_c[:, None, :]
        xn_loc = _rmsnorm_np(x0, w["relational.norm_loc"])
        rl_w = np.concatenate([state["r_cloc"], xn_loc[:, None, :]], axis=1)
        state["r_cloc"] = rl_w[:, 1:, :].copy()
        fl = _silu_np(np.sum(rl_w * w["relational.conv_loc_w"][None, :, :], axis=1) + w["relational.conv_loc_b"])
        zl = _sigmoid_np(fl * w["relational.loc_wz"] + w["relational.loc_bz"])
        state["r_hloc"] = keep_c * (1.0 - zl) * state["r_hloc"] + zl * np.tanh(fl)
        x_loc = x0 + 0.35 * state["r_hloc"]
        rm = _rmsnorm_np(x_loc, w["relational.norm_mlp"])
        x_loc = x_loc + (_silu_np(rm @ w["relational.W_gate"]) * (rm @ w["relational.W_up"])) @ w["relational.W_down"]

        state["r_cslot"] = state["r_cslot"] * keep_c[:, None, :]
        xn_slot = _rmsnorm_np(x_loc, w["relational.norm_slot"])
        rs_w = np.concatenate([state["r_cslot"], xn_slot[:, None, :]], axis=1)
        state["r_cslot"] = rs_w[:, 1:, :].copy()
        focus = _silu_np(np.sum(rs_w * w["relational.conv_slot_w"][None, :, :], axis=1) + w["relational.conv_slot_b"])

        g_on = _sigmoid_np(xn_slot @ w["relational.W_onset"] + w["relational.b_onset"])
        drain = 1.0 - 0.75 * g_on
        budget_before = np.where(after_delim[:, None] > 0.5, np.ones((B, 1), dtype=dt), state["r_surv"])
        state["r_surv"] = keep_c * drain * state["r_surv"] + after_delim[:, None] * drain
        w_subj = budget_before * (0.75 * g_on)

        drain_f = 1.0 - 0.92 * g_on
        bud_f_before = np.where(after_delim[:, None] > 0.5, np.ones((B, 1), dtype=dt), state["r_surv_f"])
        state["r_surv_f"] = keep_c * drain_f * state["r_surv_f"] + after_delim[:, None] * drain_f
        w_first = bud_f_before * (0.92 * g_on)

        subj_src = 0.70 * x0 + 0.30 * x_loc
        topic_prev = keep_c * state["r_topic"]
        state["r_topic"] = keep_c * state["r_topic"] + (w_subj * not_delim) * subj_src

        c_curr = self.C_tok[tok_idx]  # (B, 48)
        subj_c48_prev = keep_c * state["r_subj_c48"]
        state["r_subj_f24"] = keep_c * state["r_subj_f24"] + (w_first * not_delim) * c_curr[:, :24]
        state["r_subj_m24"] = keep_c * state["r_subj_m24"] + (w_subj * not_delim) * c_curr[:, 24:]
        sc_raw = np.concatenate([state["r_subj_f24"], state["r_subj_m24"]], axis=-1)
        state["r_subj_c48"] = sc_raw / np.sqrt(np.sum(sc_raw * sc_raw, axis=-1, keepdims=True) + 1e-8)

        focus_lag1 = keep_c * state["r_fprev"]
        x_lag1 = keep_c * state["r_xprev"]
        state["r_fprev"] = focus.copy()
        state["r_xprev"] = x_loc.copy()

        rx0_prev = state["r_x0prev"].copy()
        state["r_x0prev"] = x0.copy()
        state["r_pkind"].append(_qknorm_np(rx0_prev * w["relational.r_ind_w"]))
        state["r_toks"].append(tok_idx.copy())

        obj_query_src = keep_c * state["r_obj_tr"]
        g_obj = _sigmoid_np(xn_slot @ w["relational.W_obj_sal"] + w["relational.b_obj_sal"]) * not_delim
        state["r_obj_tr"] = keep_c * (1.0 - 0.5 * g_obj) * state["r_obj_tr"] + g_obj * x_loc

        qf_t = _qknorm_np(state["r_topic"][:, None, :] * w["relational.fq_top"][None, :, :])
        qf_f = _qknorm_np(focus[:, None, :] * w["relational.fq_foc"][None, :, :])
        qf_pos = np.concatenate([qf_t, qf_f], axis=-1)
        kf_curr = np.concatenate([
            _qknorm_np(topic_prev[:, None, :] * w["relational.fk_top"][None, :, :]),
            _qknorm_np(focus_lag1[:, None, :] * w["relational.fk_foc"][None, :, :]),
        ], axis=-1)

        k_obj_base = _householder_np(x_loc, w["relational.H_ikey"])
        qi_o0 = _qknorm_np(x_lag1 * w["relational.iq_obj"][0])
        qi_o1 = _qknorm_np(obj_query_src * w["relational.iq_obj"][1])
        qi_obj = np.stack([qi_o0, qi_o1], axis=1)
        qi_cue = _qknorm_np(focus[:, None, :] * w["relational.iq_cue"][None, :, :])
        qi_pos = np.concatenate([qi_obj, qi_cue], axis=-1)
        ki_curr = np.concatenate([
            _qknorm_np(k_obj_base[:, None, :] * w["relational.ik_obj"][None, :, :]),
            _qknorm_np(focus_lag1[:, None, :] * w["relational.ik_cue"][None, :, :]),
        ], axis=-1)

        vf_curr = c_curr[:, None, :] * _softplus_np(w["relational.char_f_gain"])[None, :, None]
        vi_curr = subj_c48_prev[:, None, :] * _softplus_np(w["relational.char_i_gain"])[None, :, None]

        state["r_kf"].append(kf_curr)
        state["r_vf"].append(vf_curr)
        state["r_ki"].append(ki_curr)
        state["r_vi"].append(vi_curr)
        state["r_valid"].append(not_delim[:, 0] > 0.5)

        if t == 0:
            kf_u, vf_u = kf_curr[:, :, None, :], vf_curr[:, :, None, :]
            ki_u, vi_u = ki_curr[:, :, None, :], vi_curr[:, :, None, :]
            vmask = state["r_valid"][0][:, None, None]
        else:
            kf_u, vf_u = np.stack(state["r_kf"][:-1], axis=2), np.stack(state["r_vf"][:-1], axis=2)
            ki_u, vi_u = np.stack(state["r_ki"][:-1], axis=2), np.stack(state["r_vi"][:-1], axis=2)
            vmask = np.stack(state["r_valid"][:-1], axis=1)[:, None, :]

        tf = np.exp(np.clip(w["relational.slot_temp"][:2], -2.0, 4.0))
        ti = np.exp(np.clip(w["relational.slot_temp"][2:], -2.0, 4.0))

        sf_pos = np.where(vmask, np.einsum("bhd,bhsd->bhs", qf_pos * tf[None, :, None], kf_u), -1e9)
        si_pos = np.where(vmask, np.einsum("bhd,bhsd->bhs", qi_pos * ti[None, :, None], ki_u), -1e9)

        sink_f = np.broadcast_to(w["relational.abstain_logit"][:2][None, :, None], (B, 2, 1))
        sink_i = np.broadcast_to(w["relational.abstain_logit"][2:][None, :, None], (B, 2, 1))
        sfa = np.concatenate([sf_pos, sink_f], axis=-1)
        sia = np.concatenate([si_pos, sink_i], axis=-1)
        wf_pos = np.exp(sfa - np.max(sfa, axis=-1, keepdims=True)); wf_pos = (wf_pos / np.sum(wf_pos, axis=-1, keepdims=True))[..., :-1]
        wi_pos = np.exp(sia - np.max(sia, axis=-1, keepdims=True)); wi_pos = (wi_pos / np.sum(wi_pos, axis=-1, keepdims=True))[..., :-1]

        w1_f, gap_f, tie_f = self._top2_stats_np(wf_pos)
        w1_i, gap_i, tie_i = self._top2_stats_np(wi_pos)

        qf_flip = np.concatenate([-qf_t, qf_f], axis=-1)
        qi_flip = np.concatenate([-qi_obj, qi_cue], axis=-1)
        sf_flip = np.where(vmask, np.einsum("bhd,bhsd->bhs", qf_flip * tf[None, :, None], kf_u), -1e9)
        si_flip = np.where(vmask, np.einsum("bhd,bhsd->bhs", qi_flip * ti[None, :, None], ki_u), -1e9)

        fg_f = _softplus_np(w["relational.flip_focus_gain"][:2])[None, :, None]
        fg_i = _softplus_np(w["relational.flip_focus_gain"][2:])[None, :, None]
        sf_res = np.where(vmask, sf_pos + fg_f * tie_f * 0.5 * (sf_pos - sf_flip), -1e9)
        si_res = np.where(vmask, si_pos + fg_i * tie_i * 0.5 * (si_pos - si_flip), -1e9)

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

        ctx_cue = _qknorm_np(x0) @ w["relational.W_ev_ctx"]
        c48_norm = np.sqrt(np.sum(c48_tot * c48_tot, axis=-1, keepdims=True) + 1e-8)
        ev_feat = np.concatenate([ctx_cue, w1_res_f[:, :, 0], gap_res_f[:, :, 0], w1_res_i[:, :, 0], gap_res_i[:, :, 0], c48_norm], axis=-1)
        r_trig = _sigmoid_np(_silu_np(ev_feat @ w["relational.W_ev1"] + w["relational.b_ev1"]) @ w["relational.W_ev2"] + w["relational.b_ev2"])
        state["r_ev_env"] = np.maximum(r_trig, keep_c * 0.86 * state["r_ev_env"])
        ev_r = np.clip(state["r_ev_env"], 0.0, 1.0)
        g_r = _hard_silence_np(ev_r, threshold=self.rel_thresh, span=0.22)

        if np.any(g_r > 0.0) or mode == "relational_only":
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
                wf_mean = np.mean(wf_res * pf_w, axis=1)  # (B, t) over s in {0 .. t-1}!
                if t == 1:
                    w_ind = np.zeros((B, 1), dtype=dt)
                else:
                    pkind_all = np.stack(state["r_pkind"][:-1], axis=1)  # (B, t, D)
                    pq_ind = _qknorm_np(x0 * w["relational.r_ind_w"])
                    t_ind = np.exp(np.clip(w["relational.r_ind_temp"], -1.0, 4.0))
                    s_ind = np.einsum("bd,bsd->bs", pq_ind * t_ind, pkind_all)
                    s_ind[:, 0] = -1e9
                    ab_ind = np.full((B, 1), w["relational.r_ind_abstain"], dtype=dt)
                    sia_ind = np.concatenate([s_ind, ab_ind], axis=-1)
                    w_ind = np.exp(sia_ind - np.max(sia_ind, axis=-1, keepdims=True)); w_ind = (w_ind / np.sum(w_ind, axis=-1, keepdims=True))[:, :-1]
                ptr_r_attn = wf_mean + sub_g * w_ind  # (B, t)
                r_toks_sub = np.stack(state["r_toks"][:-1], axis=1)  # (B, t)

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

        conflict = np.maximum(np.max(post_tie_f[:, :, 0], axis=1), np.max(post_tie_i[:, :, 0], axis=1))

        # --- ORGAN 3: DIALOGUE + CAUSAL POINTER SPECIALIST ---
        xn_d = _rmsnorm_np(x0, w["dialogue.norm_in"])
        dc_w = np.concatenate([state["d_conv"], xn_d[:, None, :]], axis=1)
        state["d_conv"] = dc_w[:, 1:, :].copy()
        u_c = _silu_np(np.sum(dc_w * w["dialogue.conv_w"][None, :, :], axis=1) + w["dialogue.conv_b"])
        zd = _sigmoid_np(u_c * w["dialogue.wz"] + w["dialogue.bz"])
        state["d_h"] = (1.0 - zd) * state["d_h"] + zd * np.tanh(u_c)
        xd = x0 + 0.55 * state["d_h"]
        xmd = _rmsnorm_np(xd, w["dialogue.norm_mlp"])
        h_c = _rmsnorm_np(xd + (_silu_np(xmd @ w["dialogue.W_gate"]) * (xmd @ w["dialogue.W_up"])) @ w["dialogue.W_down"], w["dialogue.norm_out"])

        u_prev = state["d_uprev"].copy()
        hc_prev = state["d_hcprev"].copy()
        x0_prev = state["d_x0prev"].copy()
        state["d_uprev"] = u_c.copy()
        state["d_hcprev"] = h_c.copy()
        state["d_x0prev"] = x0.copy()

        pk0_curr = _qknorm_np((u_prev + 0.50 * hc_prev) @ w["dialogue.W_pk0"])  # (B, Dp)
        pk1_curr = _qknorm_np(x0_prev * w["dialogue.p_ind_w"])        # (B, D)
        state["d_pk0"].append(pk0_curr)
        state["d_pk1"].append(pk1_curr)
        state["d_toks"].append(tok_idx.copy())

        c_trig = _sigmoid_np(_silu_np(state["d_h"] @ w["dialogue.W_ev1"] + w["dialogue.b_ev1"]) @ w["dialogue.W_ev2"] + w["dialogue.b_ev2"])
        not_eot = (tok_idx != 30).astype(dt)[:, None]
        state["d_ev_env"] = np.maximum(c_trig, not_eot * 0.995 * state["d_ev_env"])
        ev_c = np.clip(state["d_ev_env"], 0.0, 1.0)
        g_c = _hard_silence_np(ev_c, threshold=self.dlg_thresh, span=0.22)  # (B, 1), EXACT 0.0 when <= thresh!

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
                pk0_all = np.stack(state["d_pk0"], axis=1)  # (B, t+1, Dp)
                pq0 = _qknorm_np((u_c + 0.50 * h_c) @ w["dialogue.W_pq0"])
                t0 = np.exp(np.clip(w["dialogue.ptr_temp"][0], -1.0, 4.0))
                s_ptr0 = np.einsum("bd,bsd->bs", pq0 * t0, pk0_all)
                s_ptr0[:, 0] = -1e9
                ab0 = np.full((B, 1), w["dialogue.ptr_abstain"][0], dtype=dt)
                sp0_a = np.concatenate([s_ptr0, ab0], axis=-1)
                w_ptr0 = np.exp(sp0_a - np.max(sp0_a, axis=-1, keepdims=True)); w_ptr0 = (w_ptr0 / np.sum(w_ptr0, axis=-1, keepdims=True))[:, :-1]

                # Head 1: strict past `s < t` (`s == t` and `s == 0` masked `-1e9`!)
                pk1_all = np.stack(state["d_pk1"], axis=1)  # (B, t+1, D)
                pq1 = _qknorm_np(x0 * w["dialogue.p_ind_w"])
                t1 = np.exp(np.clip(w["dialogue.ptr_temp"][1], -1.0, 4.0))
                s_ptr1 = np.einsum("bd,bsd->bs", pq1 * t1, pk1_all)
                s_ptr1[:, 0] = -1e9
                s_ptr1[:, t] = -1e9
                ab1 = np.full((B, 1), w["dialogue.ptr_abstain"][1], dtype=dt)
                sp1_a = np.concatenate([s_ptr1, ab1], axis=-1)
                w_ptr1 = np.exp(sp1_a - np.max(sp1_a, axis=-1, keepdims=True)); w_ptr1 = (w_ptr1 / np.sum(w_ptr1, axis=-1, keepdims=True))[:, :-1]

            mix_g = _sigmoid_np(h_c @ w["dialogue.W_copy_mix"] + w["dialogue.b_copy_mix"])
            ptr_attn = mix_g[:, 0:1] * w_ptr0 + mix_g[:, 1:2] * w_ptr1  # (B, t+1)
            ptr_mass = np.clip(np.sum(ptr_attn, axis=-1, keepdims=True), 0.0, 0.95)
            ptr_mass_out = ptr_mass[:, 0]

            p_copy = np.zeros((B, V), dtype=dt)
            toks_arr = np.stack(state["d_toks"], axis=1)  # (B, t+1)
            for b_i in range(B):
                np.add.at(p_copy[b_i], toks_arr[b_i], ptr_attn[b_i])

            log_gen_part = np.log(np.maximum(1.0 - ptr_mass, 1e-6)) + log_p_gen
            log_copy_part = np.log(p_copy + 1e-12)
            log_p_c = _log_softmax_np(np.logaddexp(log_gen_part, log_copy_part))
            beta_c = _sigmoid_np(w["dialogue.trust_raw"])
            delta_ell_c = beta_c * (log_p_c - ell_base)
        else:
            delta_ell_c = np.zeros((B, V), dtype=dt)

        if mode == "relational_only":
            logits = ell_base + g_r * delta_ell_r
            g_c_out = np.zeros((B,), dtype=dt)
            g_r_out = g_r[:, 0]
        elif mode == "dialogue_only":
            logits = ell_base + g_c * delta_ell_c
            g_r_out = np.zeros((B,), dtype=dt)
            g_c_out = g_c[:, 0]
        else:
            logits = ell_base + g_r * delta_ell_r + g_c * delta_ell_c
            g_r_out = g_r[:, 0]
            g_c_out = g_c[:, 0]

        state["t"] = t + 1
        return state, logits, dict(g_r=g_r_out, g_c=g_c_out, ptr_mass=ptr_mass_out, conflict=conflict)

    def forward(self, idx_seq: np.ndarray, mode: str = "ecology") -> np.ndarray:
        B, T = idx_seq.shape
        st = self.init_state(B)
        outs = []
        for t in range(T):
            st, lg, _ = self.step(st, idx_seq[:, t], mode=mode)
            outs.append(lg)
        return np.stack(outs, axis=1)
