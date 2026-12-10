import {
  ANGLE_STEPS,
  faceAnglesEqual,
  judgeAngle,
  judgeAuto,
  poseProgress,
  prefillFaceAngles,
  serializeFaceAngles,
  stripDataUrlPrefix,
  toDataUrl,
} from './faceAngles';

const step = (key) => ANGLE_STEPS.find((s) => s.key === key);
const face = (yaw, pitch, extra = {}) => ({ usable: true, faces: 1, yaw, pitch, ...extra });
const STRAIGHT = face(0.02, 0.5);

describe('judgeAngle', () => {
  test('a clear turn is accepted', () => {
    expect(judgeAngle(step('left'), face(0.3, 0.5), STRAIGHT)).toEqual({ ok: true, message: null });
  });

  test('a turn is measured against the person\'s own straight photo', () => {
    const tiltedStraight = face(0.12, 0.5);
    expect(judgeAngle(step('left'), face(0.2, 0.5), tiltedStraight).ok).toBe(false);
    expect(judgeAngle(step('left'), face(-0.1, 0.5), tiltedStraight).ok).toBe(true);
  });

  test('a photo that still looks straight is refused', () => {
    const r = judgeAngle(step('right'), face(0.08, 0.5), STRAIGHT);
    expect(r.ok).toBe(false);
    expect(r.message).toMatch(/turn your head a bit more/i);
  });

  test('both turns to the same side are refused', () => {
    const taken = { left: face(0.3, 0.5) };
    const r = judgeAngle(step('right'), face(0.35, 0.5), STRAIGHT, taken);
    expect(r.ok).toBe(false);
    expect(r.message).toMatch(/other way/i);
    expect(judgeAngle(step('right'), face(-0.3, 0.5), STRAIGHT, taken).ok).toBe(true);
  });

  test('either sign may be "left": only opposite sides are required', () => {
    const taken = { right: face(0.3, 0.5) };
    expect(judgeAngle(step('left'), face(-0.25, 0.5), STRAIGHT, taken).ok).toBe(true);
  });

  test('chin up and down use pitch and must be opposite', () => {
    expect(judgeAngle(step('up'), face(0.02, 0.52), STRAIGHT).ok).toBe(false);
    const up = face(0.02, 0.42);
    expect(judgeAngle(step('up'), up, STRAIGHT).ok).toBe(true);
    expect(judgeAngle(step('down'), face(0.0, 0.40), STRAIGHT, { up }).ok).toBe(false);
    expect(judgeAngle(step('down'), face(0.0, 0.60), STRAIGHT, { up }).ok).toBe(true);
  });

  test('unusable photos pass on the backend message', () => {
    const r = judgeAngle(step('left'), { usable: false, message: 'The photo is blurred.' }, STRAIGHT);
    expect(r).toEqual({ ok: false, message: 'The photo is blurred.' });
    expect(judgeAngle(step('left'), null, STRAIGHT).ok).toBe(false);
  });

  test('more than one face is refused', () => {
    expect(judgeAngle(step('left'), face(0.3, 0.5, { faces: 2 }), STRAIGHT).ok).toBe(false);
  });

  test('missing measurements are refused', () => {
    expect(judgeAngle(step('left'), face(null, 0.5), STRAIGHT).ok).toBe(false);
    expect(judgeAngle(step('left'), face(0.3, 0.5), null).ok).toBe(false);
  });
});

describe('judgeAuto', () => {
  test('a chin photo is not taken automatically while the head is turned', () => {
    const turnedUp = face(0.3, 0.42);
    expect(judgeAngle(step('up'), turnedUp, STRAIGHT).ok).toBe(true);
    const r = judgeAuto(step('up'), turnedUp, STRAIGHT);
    expect(r.ok).toBe(false);
    expect(r.message).toMatch(/face the camera/i);
    expect(judgeAuto(step('up'), face(0.05, 0.42), STRAIGHT).ok).toBe(true);
  });

  test('turns are judged as in judgeAngle', () => {
    expect(judgeAuto(step('left'), face(0.3, 0.5), STRAIGHT).ok).toBe(true);
    expect(judgeAuto(step('left'), face(0.05, 0.5), STRAIGHT).ok).toBe(false);
  });
});

describe('poseProgress', () => {
  test('grows with the turn and caps at 1', () => {
    expect(poseProgress(step('left'), face(0.02, 0.5), STRAIGHT)).toBe(0);
    expect(poseProgress(step('left'), face(0.095, 0.5), STRAIGHT)).toBeCloseTo(0.5);
    expect(poseProgress(step('left'), face(0.5, 0.5), STRAIGHT)).toBe(1);
  });

  test('is 0 when turning to the side already taken', () => {
    const taken = { left: face(0.3, 0.5) };
    expect(poseProgress(step('right'), face(0.3, 0.5), STRAIGHT, taken)).toBe(0);
    expect(poseProgress(step('right'), face(-0.3, 0.5), STRAIGHT, taken)).toBe(1);
  });

  test('is null when it cannot be measured', () => {
    expect(poseProgress(step('left'), { usable: false }, STRAIGHT)).toBeNull();
    expect(poseProgress(step('left'), face(0.3, 0.5), null)).toBeNull();
  });
});

describe('angle serialization helpers', () => {
  test('toDataUrl and stripDataUrlPrefix normalize base64 strings', () => {
    expect(toDataUrl(null)).toBeNull();
    expect(toDataUrl('abc')).toBe('data:image/jpeg;base64,abc');
    expect(toDataUrl('data:image/png;base64,xyz')).toBe('data:image/png;base64,xyz');
    expect(stripDataUrlPrefix('data:image/png;base64,xyz')).toBe('xyz');
    expect(stripDataUrlPrefix('abc')).toBe('abc');
  });

  test('prefillFaceAngles and serializeFaceAngles round-trip valid angle keys', () => {
    const prefilled = prefillFaceAngles({ left: 'AAA', right: 'data:image/jpeg;base64,BBB', extra: 'CCC' });
    expect(Object.keys(prefilled)).toEqual(['left', 'right']);
    expect(prefilled.left).toEqual({ image: 'data:image/jpeg;base64,AAA', check: null });
    expect(prefilled.right).toEqual({ image: 'data:image/jpeg;base64,BBB', check: null });
    expect(serializeFaceAngles(prefilled)).toEqual({
      left: 'data:image/jpeg;base64,AAA',
      right: 'data:image/jpeg;base64,BBB',
    });
  });

  test('faceAnglesEqual compares images ignoring data URL prefix', () => {
    const a = { left: { image: 'AAA' } };
    const b = { left: { image: 'data:image/jpeg;base64,AAA', check: null } };
    expect(faceAnglesEqual(a, b)).toBe(true);
    expect(faceAnglesEqual(a, {})).toBe(false);
    expect(faceAnglesEqual(a, { left: { image: 'DDD' } })).toBe(false);
  });
});
