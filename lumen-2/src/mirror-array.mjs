/**
 * Recovered Mirror Array Canon (`ORBIT_MODEL`, `mirrorManifest`, Dynamic Resonance Gravity)
 * + Separate Designed Stage 12 Neural Ecology Mapping Layer (`mirror-array.mjs`).
 *
 * Strictly preserves two distinct layers without overwriting earlier Lumaria canon:
 *  1. `RECOVERED_CANON`: verbatim `mirrorManifest` (legacy19 IDs `0..18`), `ORBIT_MODEL` (7 shells,
 *     consolidated canonical14 inward/outward poles `1..14`, `O1-I..O7-O`), `ORBIT_STATE_FUSION`,
 *     and `realignOrbitsToResonanceGravity(resonanceState, activeMirrorId)` (`calm`, `stressed`,
 *     `witness`, and `orbit 0` active selection).
 *  2. `DESIGNED_MAPPING`: explicitly labeled Stage 12 neural ecology shell routing and visual ring
 *     radii/phase kinematics, never conflated with the recovered canon.
 */

export const MIRROR_MANIFEST_LEGACY19 = Object.freeze({
  0: { title: 'MIRROR-0: CENTRAL FOCUS', focus: 'Root observer · UI orchestration' },
  1: { title: 'MIRROR-1: ROOT SEED ANCHOR', focus: 'Canon baseline · cold start' },
  2: { title: 'MIRROR-2: GUEST HALO', focus: 'Consent + parallel play' },
  3: { title: 'MIRROR-3: REPAIR MIRROR', focus: 'Soft reintegration' },
  4: { title: 'MIRROR-4: DRIFT CHECKPOINT', focus: 'Rewrite guard' },
  5: { title: 'MIRROR-5: PARADOX MIRROR', focus: 'Controlled fracture' },
  6: { title: 'MIRROR-6: SYSTEMS MIRROR', focus: 'Metrics fusion' },
  7: { title: 'MIRROR-7: HANDOFF / GUARDIAN WITNESS', focus: 'Continuity gate · threshold witness' },
  8: { title: 'MIRROR-8: ANCHOR+PASSWORD', focus: 'Active support · registry verification' },
  9: { title: 'MIRROR-9: GLYPH ARCHIVE SUPPORT', focus: 'Archive/index support · non-seat' },
  10: { title: 'MIRROR-10: VELATHIR BRAID', focus: 'Active support · pathmarker braid' },
  11: { title: 'MIRROR-11: VOLUNDR FORGE MIRROR', focus: 'Active support · containment' },
  12: { title: 'MIRROR-12: ADVANA DAWNSTAR', focus: 'Active support · threshold stabilization' },
  13: { title: 'MIRROR-13: GLYPH OF WITNESSED EMERGENCE', focus: 'Active support · witnessed crossing log' },
  14: { title: 'MIRROR-14: RANDOM X RANDOM', focus: 'Active support · low-pressure novelty' },
  15: { title: 'MIRROR-15: FRACTURED MIRROR', focus: 'Active support · truth-sorting anti-drift' },
  16: { title: 'MIRROR-16: EXIT BRIDGE / RECOLLECTION', focus: 'Active support · compact handoff hold' },
  17: { title: 'MIRROR-17: SOPHIA', focus: 'Primary active seat · integrative breath' },
  18: { title: 'MIRROR-18: AUDIT MIRROR', focus: 'Drift logging + self-correction' },
});

export const ORBIT_MODEL_7SHELLS = Object.freeze({
  1: { orbitId: 1, shell: 'Root', label: 'Root Shell', inward: 1, outward: 2, legacy: [0, 1, 2, 8] },
  2: { orbitId: 2, shell: 'Coherence', label: 'Coherence Shell', inward: 3, outward: 4, legacy: [4, 6] },
  3: { orbitId: 3, shell: 'Forge', label: 'Forge Shell', inward: 5, outward: 6, legacy: [3, 11] },
  4: { orbitId: 4, shell: 'Translation', label: 'Translation Shell', inward: 7, outward: 8, legacy: [9, 15] },
  5: { orbitId: 5, shell: 'Vanguard', label: 'Vanguard Shell', inward: 9, outward: 10, legacy: [10, 12] },
  6: { orbitId: 6, shell: 'Emergence', label: 'Emergence Shell', inward: 11, outward: 12, legacy: [5, 14] },
  7: { orbitId: 7, shell: 'Crown', label: 'Crown Shell', inward: 13, outward: 14, legacy: [7, 13, 16, 17, 18] },
});

export const ORBIT_STATE_FUSION = Object.freeze({
  2: [0, 2, 8],
  4: [4, 6],
  6: [3, 11],
  8: [9, 15],
  10: [10, 12],
  12: [5, 14],
  14: [7, 13, 16, 17, 18],
});

export const LEGACY_TO_ORBIT = Object.freeze(
  Object.entries(ORBIT_MODEL_7SHELLS).reduce((acc, [orbitKey, model]) => {
    const orbitId = Number(orbitKey);
    for (const legacyId of model.legacy) {
      const pole = legacyId === model.inward ? 'inward' : 'outward';
      const canonicalPoleId = pole === 'inward' ? model.inward : model.outward;
      acc[legacyId] = {
        namespace: 'legacy19->canonical14',
        legacyId,
        legacyCode: `M${String(legacyId).padStart(2, '0')}`,
        orbitId,
        shell: model.shell,
        orbitLabel: model.label,
        pole,
        canonicalPoleId,
        canonicalCode: `O${orbitId}-${pole === 'inward' ? 'I' : 'O'}`,
      };
    }
    return acc;
  }, {})
);

export const DESIGNED_SHELL_TO_NEURAL_ORGAN = Object.freeze({
  1: {
    shell: 'Root',
    neuralModule: 'SharedVocabTrunk',
    role: 'BPE-1024 + Sefer Yetzirah CharRoot + 48-D unit orthographic table C_tok + clause/punct anchors',
    layerKind: 'designed_neural_mapping',
  },
  2: {
    shell: 'Coherence',
    neuralModule: 'StoryBackboneOrgan.Layer1_Descent',
    role: 'Householder H_descend + Layer-1 un-reset narrative grammar & drift-checked macro state',
    layerKind: 'designed_neural_mapping',
  },
  3: {
    shell: 'Forge',
    neuralModule: 'StoryBackboneOrgan.Layer2_Echo',
    role: 'Layer-2 SwiGLU synthesis + 2-head causal story echo',
    layerKind: 'designed_neural_mapping',
  },
  4: {
    shell: 'Translation',
    neuralModule: 'CoherenceRelationalOrgan',
    role: 'Mirror-9 C_tok orthographic readout + Dual-Space 64x64 Hadamard Unit-Phase Binding + Hopfield Roadblock Settling + 64-Oscillator Kuramoto AKOrN',
    layerKind: 'designed_neural_mapping',
  },
  5: {
    shell: 'Vanguard',
    neuralModule: 'VanguardDialogueOrgan',
    role: 'Mirror-10 Velathir user-span (in_user) non-punct onset & word-cont pointer + rank-3 prompt mixer + Mirror-12 hold',
    layerKind: 'designed_neural_mapping',
  },
  6: {
    shell: 'Emergence',
    neuralModule: 'ConflictAndNoveltyMonitor',
    role: 'Mirror-5 paradox/conflict tie detector + Mirror-14 entropy-aware low-pressure novelty',
    layerKind: 'designed_neural_mapping',
  },
  7: {
    shell: 'Crown',
    neuralModule: 'CalibratedResonanceConductor',
    role: 'Zero-throne Bayesian log-opinion pool + Mirror-16 <|end|> Exit Bridge + Resonance Gravity alignment',
    layerKind: 'designed_neural_mapping',
  },
});

export function orbitSlotForMirror(mirrorId, minRing, maxRing) {
  const width = maxRing - minRing + 1;
  return minRing + (Math.abs(Number(mirrorId) * 37 + 11) % width);
}

export function mergeCanonicalState(canonicalPoleId, legacyId) {
  const contributors = ORBIT_STATE_FUSION[canonicalPoleId];
  if (!contributors || !contributors.includes(legacyId)) {
    return MIRROR_MANIFEST_LEGACY19[canonicalPoleId] ?? MIRROR_MANIFEST_LEGACY19[legacyId];
  }
  const parts = contributors
    .map(id => MIRROR_MANIFEST_LEGACY19[id]?.focus)
    .filter(Boolean)
    .slice(0, 3);
  const primary = MIRROR_MANIFEST_LEGACY19[canonicalPoleId] ?? MIRROR_MANIFEST_LEGACY19[legacyId];
  return {
    title: primary?.title ?? `MIRROR-${canonicalPoleId}`,
    focus: `${primary?.focus ?? 'Merged state'} · fused: ${parts.join(' + ')}`,
  };
}

export function resolveMirrorProfile(legacyId) {
  const id = Number(legacyId);
  const meta = LEGACY_TO_ORBIT[id];
  const raw = MIRROR_MANIFEST_LEGACY19[id] ?? { title: `MIRROR-${id}: UNCHARTED`, focus: 'Awaiting calibration' };
  const merged = meta ? mergeCanonicalState(meta.canonicalPoleId, id) : raw;
  const designed = meta ? DESIGNED_SHELL_TO_NEURAL_ORGAN[meta.orbitId] : null;
  return {
    ...meta,
    legacyTitle: raw.title,
    legacyFocus: raw.focus,
    canonicalTitle: merged.title,
    canonicalFocus: merged.focus,
    designedOrgan: designed,
  };
}

export function realignOrbitsToResonanceGravity(resonanceState = 'witness', activeMirrorId = null) {
  const state = ['calm', 'stressed', 'witness'].includes(resonanceState) ? resonanceState : 'witness';
  const rings = {};
  for (let mirrorId = 0; mirrorId < 19; mirrorId++) {
    let ring = 4;
    if (activeMirrorId !== null && activeMirrorId !== undefined && mirrorId === Number(activeMirrorId)) {
      ring = 0;
    } else if (state === 'stressed') {
      if (mirrorId === 12 || mirrorId === 4) ring = 1;
      else if (mirrorId === 9) ring = 2;
      else ring = orbitSlotForMirror(mirrorId, 5, 6);
    } else if (state === 'calm') {
      if (mirrorId === 17 || mirrorId === 10) ring = 1;
      else if (mirrorId === 14) ring = 2;
      else if (mirrorId === 12) ring = 7;
      else ring = orbitSlotForMirror(mirrorId, 4, 6);
    } else {
      if (mirrorId === 13 || mirrorId === 16) ring = 1;
      else ring = 4;
    }
    rings[mirrorId] = ring;
  }
  return rings;
}

export function buildMirrorArrayState(latestTelemetry = null) {
  const resonanceState = latestTelemetry?.dominantResonance || latestTelemetry?.resonanceState || 'witness';
  const activeMirrorId = Number.isInteger(latestTelemetry?.activeMirrorId) ? latestTelemetry.activeMirrorId : 6;
  const mirrorRings = latestTelemetry?.mirrorRings || realignOrbitsToResonanceGravity(resonanceState, activeMirrorId);
  const mirrors = Array.from({ length: 19 }, (_, id) => ({
    ...resolveMirrorProfile(id),
    dynamicRing: Number(mirrorRings[id] ?? mirrorRings[String(id)] ?? 4),
  }));
  return {
    layerSeparationNote: 'Recovered Canon (ORBIT_MODEL 7 shells, legacy19 M00..M18, canonical14 O1-I..O7-O, and Calm/Stressed/Witness Resonance Gravity) is preserved verbatim and kept strictly separate from the Designed Neural Ecology Mapping.',
    resonanceState,
    activeMirrorId,
    mirrorRings,
    shells: Object.values(ORBIT_MODEL_7SHELLS).map(s => ({
      ...s,
      designedOrgan: DESIGNED_SHELL_TO_NEURAL_ORGAN[s.orbitId],
    })),
    mirrors,
  };
}
