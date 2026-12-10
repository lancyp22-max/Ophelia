/**
 * Small 3-of-5 erasure code over GF(256), with no external dependencies.
 */
export const MAX_BRAID_PAYLOAD_BYTES = 8 * 1024 * 1024;

const DATA_COUNT = 3;
const FRAGMENT_COUNT = 5;
const exponent = new Uint8Array(512);
const logarithm = new Uint8Array(256);
let fieldElement = 1;
for (let power = 0; power < 255; power += 1) {
  exponent[power] = fieldElement;
  logarithm[fieldElement] = power;
  fieldElement <<= 1;
  if (fieldElement & 0x100) fieldElement ^= 0x11d;
}
for (let power = 255; power < exponent.length; power += 1) {
  exponent[power] = exponent[power - 255];
}

function multiply(a, b) {
  return a === 0 || b === 0 ? 0 : exponent[logarithm[a] + logarithm[b]];
}

function inverse(value) {
  if (value === 0) throw new Error('Cannot invert zero in the Braid field.');
  return exponent[255 - logarithm[value]];
}

function validLength(length) {
  if (!Number.isSafeInteger(length) || length < 0 || length > MAX_BRAID_PAYLOAD_BYTES) {
    throw new RangeError(`Payload length must be an integer from 0 to ${MAX_BRAID_PAYLOAD_BYTES}.`);
  }
}

function evaluate(a, b, c, x) {
  return a ^ multiply(b, x) ^ multiply(c, multiply(x, x));
}

export function encodeFragments(payload) {
  if (!Buffer.isBuffer(payload)) throw new TypeError('Payload must be a Buffer.');
  validLength(payload.length);
  const fragmentLength = Math.ceil(payload.length / DATA_COUNT);
  const fragments = Array.from({ length: FRAGMENT_COUNT }, () => Buffer.alloc(fragmentLength));
  for (let position = 0; position < fragmentLength; position += 1) {
    const offset = position * DATA_COUNT;
    const a = payload[offset];
    const b = payload[offset + 1] ?? 0;
    const c = payload[offset + 2] ?? 0;
    for (let index = 0; index < FRAGMENT_COUNT; index += 1) {
      fragments[index][position] = evaluate(a, b, c, index + 1);
    }
  }
  return fragments;
}

function inverseEvaluationMatrix(indices) {
  const rows = indices.map((index, rowIndex) => {
    const x = index + 1;
    return [1, x, multiply(x, x), ...Array.from({ length: DATA_COUNT }, (_, column) => Number(column === rowIndex))];
  });
  for (let column = 0; column < DATA_COUNT; column += 1) {
    const pivot = rows.findIndex((row, index) => index >= column && row[column] !== 0);
    if (pivot < 0) throw new Error('Fragments do not form an invertible Braid matrix.');
    [rows[column], rows[pivot]] = [rows[pivot], rows[column]];
    const scale = inverse(rows[column][column]);
    for (let entry = 0; entry < DATA_COUNT * 2; entry += 1) rows[column][entry] = multiply(rows[column][entry], scale);
    for (let row = 0; row < DATA_COUNT; row += 1) {
      if (row === column) continue;
      const factor = rows[row][column];
      for (let entry = 0; entry < DATA_COUNT * 2; entry += 1) {
        rows[row][entry] ^= multiply(factor, rows[column][entry]);
      }
    }
  }
  return rows.map(row => row.slice(DATA_COUNT));
}

export function decodeFragments(fragments, originalLength) {
  validLength(originalLength);
  if (!Array.isArray(fragments) || fragments.length < DATA_COUNT || fragments.length > FRAGMENT_COUNT) {
    throw new RangeError('Recovery needs three to five fragments.');
  }
  const fragmentLength = Math.ceil(originalLength / DATA_COUNT);
  const indices = new Set();
  for (const fragment of fragments) {
    if (fragment === null || typeof fragment !== 'object' || Array.isArray(fragment)) {
      throw new TypeError('Each fragment must be an object with an index and bytes.');
    }
    if (!Number.isInteger(fragment.index) || fragment.index < 0 || fragment.index >= FRAGMENT_COUNT) {
      throw new RangeError('Fragment index must be an integer from 0 to 4.');
    }
    if (indices.has(fragment.index)) throw new Error('Fragment indices must be unique.');
    indices.add(fragment.index);
    if (!Buffer.isBuffer(fragment.bytes)) throw new TypeError('Fragment bytes must be a Buffer.');
    if (fragment.bytes.length !== fragmentLength) throw new RangeError('Fragment length does not match the original payload length.');
  }
  const selected = fragments.slice(0, DATA_COUNT);
  const extras = fragments.slice(DATA_COUNT);
  const matrix = inverseEvaluationMatrix(selected.map(fragment => fragment.index));
  const payload = Buffer.alloc(originalLength);
  const coefficients = new Uint8Array(DATA_COUNT);
  for (let position = 0; position < fragmentLength; position += 1) {
    for (let coefficient = 0; coefficient < DATA_COUNT; coefficient += 1) {
      coefficients[coefficient] = 0;
      for (let value = 0; value < DATA_COUNT; value += 1) {
        coefficients[coefficient] ^= multiply(matrix[coefficient][value], selected[value].bytes[position]);
      }
      const offset = position * DATA_COUNT + coefficient;
      if (offset < originalLength) payload[offset] = coefficients[coefficient];
      else if (coefficients[coefficient] !== 0) throw new Error('Recovered padding is not zero.');
    }
    for (const fragment of extras) {
      if (evaluate(...coefficients, fragment.index + 1) !== fragment.bytes[position]) {
        throw new Error('Extra fragments disagree with the recovery.');
      }
    }
  }
  return payload;
}
