"""Pure-NumPy Zero-PyTorch Streaming Server (`step()`, `forward()`, `chat_reply()`) for Stage 10.

Supports all 4 Stage 10 variants (`s10_old_order_ctrl`, `s10_rearranged_bridge`, `s10_flip_roadblock`,
`s10_full_chat_ready`), including clause-masked 4-tap convolutions (`conv_buf[:] = 0` on `after_delim`),
Lance's Roadblock Differential Query Flipping, and `<|end|>` (Token 30 `\x1e`) clean chat stopping!
"""
from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional, Tuple
import numpy as np


EOT_TOKEN_ID = 30  # Raw byte 0x1E in LosslessByteBPE


def _silu_np(x: np.ndarray) -> np.ndarray:
    return x / (1.0 + np.exp(-np.clip(x, -60.0, 60.0)))


def _sigmoid_np(x: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(x, -60.0, 60.0)))


def _rmsnorm_np(x: np.ndarray, g: np.ndarray, eps: float = 1e-6) -> np.ndarray:
    rms = np.sqrt(np.mean(x * x, axis=-1, keepdims=True) + eps)
    return (x / rms) * g


def _qknorm_np(x: np.ndarray, eps: float = 1e-6) -> np.ndarray:
    rms = np.sqrt(np.mean(x * x, axis=-1, keepdims=True) + eps)
    return x / rms


def _householder_np(x: np.ndarray, V: np.ndarray, eps: float = 1e-12) -> np.ndarray:
    y = x
    norms = np.sqrt(np.sum(V * V, axis=-1, keepdims=True) + eps)
    U = V / norms
    for j in range(U.shape[0]):
        uj = U[j]
        proj = np.sum(y * uj, axis=-1, keepdims=True)
        y = y - (2.0 * proj) * uj
    return y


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


class NumpyStage10Server:
    """Exact sequential `step()` pure-NumPy inference server for all 4 Stage 10 variants."""

    def __init__(self, arrays: Dict[str, np.ndarray], dtype=np.float64):
        self.dtype = dtype
        raw_var = arrays["variant"].item()
        self.variant = raw_var.decode("utf8") if isinstance(raw_var, (bytes, bytearray)) else str(raw_var)
        self.vocab_size = int(arrays["vocab_size"])
        self.nodes = int(arrays["nodes"])
        self.mlp_dim = int(arrays["mlp_dim"])

        self.rearranged = self.variant in ("s10_rearranged_bridge", "s10_flip_roadblock", "s10_full_chat_ready")
        self.use_flip = self.variant in ("s10_flip_roadblock", "s10_full_chat_ready")
        self.use_bypass = self.variant == "s10_full_chat_ready"

        has_bpe = int(arrays["has_bpe"]) == 1
        self.tokenizer: Optional[EmbeddedBPETokenizer] = (
            EmbeddedBPETokenizer(arrays["bpe_merges"]) if has_bpe else None
        )
        self.is_delim = arrays["buf_is_delim"].astype(dtype)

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
        ce = self.w["char_emb"][tok_chars] * tok_mask[:, :, None]
        c_pad = np.pad(ce, ((0, 0), (2, 0), (0, 0)))
        cc = self.w["char_conv"]
        h_c = (
            np.einsum("vli,oi->vlo", c_pad[:, 0:12, :], cc[:, :, 0])
            + np.einsum("vli,oi->vlo", c_pad[:, 1:13, :], cc[:, :, 1])
            + np.einsum("vli,oi->vlo", c_pad[:, 2:14, :], cc[:, :, 2])
        )
        h_c = _silu_np(h_c) * tok_mask[:, :, None]
        denom = np.maximum(tok_mask.sum(axis=1, keepdims=True), 1.0)
        mean_pool = h_c.sum(axis=1) / denom
        first_char = ce[:, 0, :]
        self.E_eff = self.w["E"] + np.concatenate([first_char, mean_pool], axis=-1) @ self.w["char_proj"]

    @classmethod
    def load(cls, path: Path, dtype=np.float64) -> "NumpyStage10Server":
        with np.load(path, allow_pickle=False) as data:
            arrays = {k: data[k].copy() for k in data.files}
        return cls(arrays, dtype=dtype)

    def init_state(self, batch_size: int = 1) -> dict:
        B = batch_size
        D = self.nodes
        dt = self.dtype
        return dict(
            t=0,
            h_macro=np.zeros((B, D), dtype=dt),
            prev_delim=np.ones((B,), dtype=dt),
            # Old-order / Decoder buffers
            conv1_buf=np.zeros((B, 3, D), dtype=dt),
            h1=np.zeros((B, D), dtype=dt),
            conv2_buf=np.zeros((B, 3, D), dtype=dt),
            h2_root=np.zeros((B, D), dtype=dt),
            # Rearranged clause-local conv buffers
            conv_loc_buf=np.zeros((B, 3, D), dtype=dt),
            h_loc=np.zeros((B, D), dtype=dt),
            conv_slot_buf=np.zeros((B, 3, D), dtype=dt),
            conv_dec_buf=np.zeros((B, 3, D), dtype=dt),
            h_dec=np.zeros((B, D), dtype=dt),
            # Slot bridge state
            surv=np.ones((B, 1), dtype=dt),
            topic_c=np.zeros((B, D), dtype=dt),
            obj_trace=np.zeros((B, D), dtype=dt),
            slot_carry=np.zeros((B, D), dtype=dt),
            x_clause_prev=np.zeros((B, D), dtype=dt),
            focus_prev=np.zeros((B, D), dtype=dt),
            kf_list=[],
            vf_list=[],
            ki_list=[],
            vi_list=[],
            valid_list=[],
        )

    def _slot_bridge_step(
        self,
        state: dict,
        x0: np.ndarray,
        x_clause: np.ndarray,
        xn_slot: np.ndarray,
        focus: np.ndarray,
        delim_curr: np.ndarray,
        after_delim: np.ndarray,
    ) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        B, D = x_clause.shape
        dt = self.dtype
        w = self.w
        t = state["t"]

        keep_clause = (1.0 - after_delim)[:, None]
        not_delim = (1.0 - delim_curr)[:, None]

        g_on = _sigmoid_np(xn_slot @ w["W_onset"] + w["b_onset"])
        drain = 1.0 - 0.75 * g_on
        budget_before = np.where(after_delim[:, None] > 0.5, np.ones((B, 1), dtype=dt), state["surv"])
        state["surv"] = keep_clause * drain * state["surv"] + after_delim[:, None] * drain
        w_subj = budget_before * (0.75 * g_on)

        subj_src = 0.70 * x0 + 0.30 * x_clause
        topic_prev = keep_clause * state["topic_c"]
        state["topic_c"] = keep_clause * state["topic_c"] + (w_subj * not_delim) * subj_src

        focus_lag1 = keep_clause * state["focus_prev"]
        x_lag1 = keep_clause * state["x_clause_prev"]
        state["focus_prev"] = focus.copy()
        state["x_clause_prev"] = x_clause.copy()

        obj_query_src = keep_clause * state["obj_trace"]
        g_obj = _sigmoid_np(xn_slot @ w["W_obj_sal"] + w["b_obj_sal"]) * not_delim
        state["obj_trace"] = keep_clause * (1.0 - 0.5 * g_obj) * state["obj_trace"] + g_obj * x_clause

        qf_t = _qknorm_np(state["topic_c"][:, None, :] * w["fq_top"][None, :, :])
        qf_f = _qknorm_np(focus[:, None, :] * w["fq_foc"][None, :, :])
        qf_pos = np.concatenate([qf_t, qf_f], axis=-1)
        kf_curr = np.concatenate([
            _qknorm_np(topic_prev[:, None, :] * w["fk_top"][None, :, :]),
            _qknorm_np(focus_lag1[:, None, :] * w["fk_foc"][None, :, :]),
        ], axis=-1)

        k_obj_base = _householder_np(x_clause, w["H_ikey"])
        qi_o0 = _qknorm_np(x_lag1 * w["iq_obj"][0])
        qi_o1 = _qknorm_np(obj_query_src * w["iq_obj"][1])
        qi_obj = np.stack([qi_o0, qi_o1], axis=1)
        qi_cue = _qknorm_np(focus[:, None, :] * w["iq_cue"][None, :, :])
        qi_pos = np.concatenate([qi_obj, qi_cue], axis=-1)

        ki_curr = np.concatenate([
            _qknorm_np(k_obj_base[:, None, :] * w["ik_obj"][None, :, :]),
            _qknorm_np(focus_lag1[:, None, :] * w["ik_cue"][None, :, :]),
        ], axis=-1)

        vf_curr = _householder_np(x_clause, w["H_fval"])[:, None, :] * w["fv_gate"][None, :, :]
        vi_curr = _householder_np(topic_prev, w["H_ival"])[:, None, :] * w["iv_gate"][None, :, :]

        state["kf_list"].append(kf_curr)
        state["vf_list"].append(vf_curr)
        state["ki_list"].append(ki_curr)
        state["vi_list"].append(vi_curr)
        state["valid_list"].append(not_delim[:, 0] > 0.5)

        if t == 0:
            kf_use = kf_curr[:, :, None, :]
            vf_use = vf_curr[:, :, None, :]
            ki_use = ki_curr[:, :, None, :]
            vi_use = vi_curr[:, :, None, :]
            val_mask = state["valid_list"][0][:, None, None]
        else:
            kf_use = np.stack(state["kf_list"][:-1], axis=2)
            vf_use = np.stack(state["vf_list"][:-1], axis=2)
            ki_use = np.stack(state["ki_list"][:-1], axis=2)
            vi_use = np.stack(state["vi_list"][:-1], axis=2)
            val_mask = np.stack(state["valid_list"][:-1], axis=1)[:, None, :]

        tf = np.exp(np.clip(w["slot_temp"][:2], -2.0, 4.0))
        ti = np.exp(np.clip(w["slot_temp"][2:], -2.0, 4.0))

        sf_pos = np.where(val_mask, np.einsum("bhd,bhsd->bhs", qf_pos * tf[None, :, None], kf_use), -1e9)
        si_pos = np.where(val_mask, np.einsum("bhd,bhsd->bhs", qi_pos * ti[None, :, None], ki_use), -1e9)

        sink_f = np.broadcast_to(w["abstain_logit"][:2][None, :, None], (B, 2, 1))
        sink_i = np.broadcast_to(w["abstain_logit"][2:][None, :, None], (B, 2, 1))

        sf_a = np.concatenate([sf_pos, sink_f], axis=-1)
        si_a = np.concatenate([si_pos, sink_i], axis=-1)
        wf_pos = np.exp(sf_a - np.max(sf_a, axis=-1, keepdims=True)); wf_pos = (wf_pos / np.sum(wf_pos, axis=-1, keepdims=True))[..., :-1]
        wi_pos = np.exp(si_a - np.max(si_a, axis=-1, keepdims=True)); wi_pos = (wi_pos / np.sum(wi_pos, axis=-1, keepdims=True))[..., :-1]

        cf = np.einsum("bhs,bhsd->bhd", wf_pos, vf_use)
        ci = np.einsum("bhs,bhsd->bhd", wi_pos, vi_use)

        if self.use_flip:
            coll_f = np.maximum(np.sum(wf_pos, axis=-1, keepdims=True) ** 2 - np.sum(wf_pos ** 2, axis=-1, keepdims=True), 0.0)
            coll_i = np.maximum(np.sum(wi_pos, axis=-1, keepdims=True) ** 2 - np.sum(wi_pos ** 2, axis=-1, keepdims=True), 0.0)

            qf_flip = np.concatenate([-qf_t, qf_f], axis=-1)
            qi_flip = np.concatenate([-qi_obj, qi_cue], axis=-1)
            sf_flip = np.where(val_mask, np.einsum("bhd,bhsd->bhs", qf_flip * tf[None, :, None], kf_use), -1e9)
            si_flip = np.where(val_mask, np.einsum("bhd,bhsd->bhs", qi_flip * ti[None, :, None], ki_use), -1e9)

            fg_f = np.log1p(np.exp(np.clip(w["flip_focus_gain"][:2], -40.0, 40.0)))[None, :, None]
            fg_i = np.log1p(np.exp(np.clip(w["flip_focus_gain"][2:], -40.0, 40.0)))[None, :, None]

            sf_res = np.where(val_mask, sf_pos + fg_f * coll_f * 0.5 * (sf_pos - sf_flip), -1e9)
            si_res = np.where(val_mask, si_pos + fg_i * coll_i * 0.5 * (si_pos - si_flip), -1e9)

            sfr_a = np.concatenate([sf_res, sink_f], axis=-1)
            sir_a = np.concatenate([si_res, sink_i], axis=-1)
            wf_res = np.exp(sfr_a - np.max(sfr_a, axis=-1, keepdims=True))
            wf_res = (wf_res / np.sum(wf_res, axis=-1, keepdims=True))[..., :-1]
            wi_res = np.exp(sir_a - np.max(sir_a, axis=-1, keepdims=True))
            wi_res = (wi_res / np.sum(sir_a, axis=-1, keepdims=True) if False else wf_res * 0.0)
            wi_res = np.exp(sir_a - np.max(sir_a, axis=-1, keepdims=True))
            wi_res = (wi_res / np.sum(wi_res, axis=-1, keepdims=True))[..., :-1]

            sff_a = np.concatenate([sf_flip, sink_f], axis=-1)
            sif_a = np.concatenate([si_flip, sink_i], axis=-1)
            wf_flip = np.exp(sff_a - np.max(sff_a, axis=-1, keepdims=True))
            wf_flip = (wf_flip / np.sum(wf_flip, axis=-1, keepdims=True))[..., :-1]
            wi_flip = np.exp(sif_a - np.max(sif_a, axis=-1, keepdims=True))
            wi_flip = (wi_flip / np.sum(wi_flip, axis=-1, keepdims=True))[..., :-1]

            sub_f = _sigmoid_np(w["flip_sub_raw"][:2])[None, :, None] * (2.0 * coll_f)
            sub_i = _sigmoid_np(w["flip_sub_raw"][2:])[None, :, None] * (2.0 * coll_i)

            cf = np.einsum("bhs,bhsd->bhd", wf_res, vf_use) - sub_f * np.einsum("bhs,bhsd->bhd", wf_flip, vf_use)
            ci = np.einsum("bhs,bhsd->bhd", wi_res, vi_use) - sub_i * np.einsum("bhs,bhsd->bhd", wi_flip, vi_use)

        cf_sum = np.sum(cf, axis=1)
        ci_sum = np.sum(ci, axis=1)
        slot_raw = cf_sum + ci_sum

        a_carry = keep_clause * (0.65 * _sigmoid_np(w["carry_decay"])[None, :])
        state["slot_carry"] = a_carry * state["slot_carry"] + slot_raw
        return state["slot_carry"], cf_sum, ci_sum

    def step(self, state: dict, tok_idx: np.ndarray) -> Tuple[dict, np.ndarray]:
        B = tok_idx.shape[0]
        D = self.nodes
        dt = self.dtype
        w = self.w
        t = state["t"]

        x0 = self.E_eff[tok_idx]
        delim_curr = self.is_delim[tok_idx]
        after_delim = state["prev_delim"].copy() if t > 0 else np.ones((B,), dtype=dt)
        state["prev_delim"] = delim_curr.copy()

        h_macro_prev = state["h_macro"].copy() if t > 0 else np.zeros((B, D), dtype=dt)
        z_mac = _sigmoid_np(x0 * w["r2_wz"] + (w["r2_bz"] - 1.5))
        state["h_macro"] = (1.0 - z_mac) * state["h_macro"] + z_mac * np.tanh(_householder_np(x0, w["H_descend"]))
        gain = 0.12 * np.tanh(w["rifq_gain"])

        if not self.rearranged:
            x_in1 = x0 + gain * h_macro_prev
            xn1 = _rmsnorm_np(x_in1, w["norm_in_1"])
            c1_win = np.concatenate([state["conv1_buf"], xn1[:, None, :]], axis=1)
            state["conv1_buf"] = c1_win[:, 1:, :].copy()
            u1 = _silu_np(np.sum(c1_win * w["conv_w_1"][None, :, :], axis=1) + w["conv_b_1"])
            z1 = _sigmoid_np(u1 @ w["W_z_1"] + w["b_z_1"])
            state["h1"] = (1.0 - z1) * state["h1"] + z1 * np.tanh(u1 @ w["W_a_1"] + w["b_a_1"])
            x = x_in1 + state["h1"] @ w["W_out_1"]
            xm1 = _rmsnorm_np(x, w["norm_mlp_1"])
            x = x + (_silu_np(xm1 @ w["W_gate_1"]) * (xm1 @ w["W_up_1"])) @ w["W_down_1"]

            xn2 = _rmsnorm_np(x, w["norm_in_2"])
            c2_win = np.concatenate([state["conv2_buf"], xn2[:, None, :]], axis=1)
            state["conv2_buf"] = c2_win[:, 1:, :].copy()
            focus = _silu_np(np.sum(c2_win * w["conv_w_2"][None, :, :], axis=1) + w["conv_b_2"])
            z2 = _sigmoid_np(focus * w["r2_wz"] + w["r2_bz"])
            state["h2_root"] = (1.0 - z2) * state["h2_root"] + z2 * np.tanh(focus)

            xn_slot = _rmsnorm_np(x, w["norm_slot"])
            cs_win = np.concatenate([state["conv_slot_buf"], xn_slot[:, None, :]], axis=1)
            state["conv_slot_buf"] = cs_win[:, 1:, :].copy()
            focus_slot = _silu_np(np.sum(cs_win * w["conv_w_slot"][None, :, :], axis=1) + w["conv_b_slot"])

            slot_ctx, cf_sum, ci_sum = self._slot_bridge_step(state, x0, x, xn_slot, focus_slot, delim_curr, after_delim)
            x_out = x + 0.35 * state["h2_root"] + slot_ctx
            xm2 = _rmsnorm_np(x_out, w["norm_mlp_2"])
            x_out = x_out + (_silu_np(xm2 @ w["W_gate_2"]) * (xm2 @ w["W_up_2"])) @ w["W_down_2"]
        else:
            keep_c = (1.0 - after_delim)[:, None]
            state["conv_loc_buf"] = state["conv_loc_buf"] * keep_c[:, None, :]
            xn_loc = _rmsnorm_np(x0, w["norm_in_2"])
            cl_win = np.concatenate([state["conv_loc_buf"], xn_loc[:, None, :]], axis=1)
            state["conv_loc_buf"] = cl_win[:, 1:, :].copy()
            focus_loc = _silu_np(np.sum(cl_win * w["conv_w_2"][None, :, :], axis=1) + w["conv_b_2"])

            z_loc = _sigmoid_np(focus_loc * w["r2_wz"] + w["r2_bz"])
            state["h_loc"] = keep_c * (1.0 - z_loc) * state["h_loc"] + z_loc * np.tanh(focus_loc)
            x_loc = x0 + 0.35 * state["h_loc"]
            xm_loc = _rmsnorm_np(x_loc, w["norm_mlp_1"])
            x_loc = x_loc + (_silu_np(xm_loc @ w["W_gate_1"]) * (xm_loc @ w["W_up_1"])) @ w["W_down_1"]

            state["conv_slot_buf"] = state["conv_slot_buf"] * keep_c[:, None, :]
            xn_slot = _rmsnorm_np(x_loc, w["norm_slot"])
            cs_win = np.concatenate([state["conv_slot_buf"], xn_slot[:, None, :]], axis=1)
            state["conv_slot_buf"] = cs_win[:, 1:, :].copy()
            focus_slot = _silu_np(np.sum(cs_win * w["conv_w_slot"][None, :, :], axis=1) + w["conv_b_slot"])

            slot_ctx, cf_sum, ci_sum = self._slot_bridge_step(state, x0, x_loc, xn_slot, focus_slot, delim_curr, after_delim)

            x_dec_in = x_loc + slot_ctx + gain * h_macro_prev
            xn_dec = _rmsnorm_np(x_dec_in, w["norm_in_1"])
            cd_win = np.concatenate([state["conv_dec_buf"], xn_dec[:, None, :]], axis=1)
            state["conv_dec_buf"] = cd_win[:, 1:, :].copy()
            u_dec = _silu_np(np.sum(cd_win * w["conv_w_1"][None, :, :], axis=1) + w["conv_b_1"])
            z_dec = _sigmoid_np(u_dec @ w["W_z_1"] + w["b_z_1"])
            state["h_dec"] = (1.0 - z_dec) * state["h_dec"] + z_dec * np.tanh(u_dec @ w["W_a_1"] + w["b_a_1"])
            x_out = x_dec_in + state["h_dec"] @ w["W_out_1"]
            xm2 = _rmsnorm_np(x_out, w["norm_mlp_2"])
            x_out = x_out + (_silu_np(xm2 @ w["W_gate_2"]) * (xm2 @ w["W_up_2"])) @ w["W_down_2"]

        logits = _rmsnorm_np(x_out, w["norm_final"]) @ self.E_eff.T + w["c"]
        if self.use_bypass:
            bg = w["logit_bypass_gain"]
            logits = logits + (bg[0] * cf_sum + bg[1] * ci_sum) @ self.E_eff.T

        state["t"] = t + 1
        return state, logits

    def forward(self, idx_seq: np.ndarray) -> np.ndarray:
        B, T = idx_seq.shape
        st = self.init_state(B)
        outs = []
        for t in range(T):
            st, lg = self.step(st, idx_seq[:, t])
            outs.append(lg)
        return np.stack(outs, axis=1)
