import { FACE_HEIGHT, FACE_TOP, PASSPORT_ASPECT, centerPortraitRect, passportCropRect } from './passportPhoto';

describe('passportCropRect', () => {
  it('frames the face in a 7:9 portrait with room above and below', () => {
    // 1280x720 frame, face 200 px tall in the middle
    const box = [560 / 1280, 220 / 720, 720 / 1280, 420 / 720];
    const rect = passportCropRect(box, 1280, 720);
    expect(rect.height).toBe(400); // 200 / 0.5
    expect(rect.width).toBe(311); // 400 * 7/9
    expect(rect.x).toBe(Math.round(640 - (400 * PASSPORT_ASPECT) / 2));
    expect(rect.y).toBe(220 - FACE_TOP * 400);
    // The face sits inside the crop at the intended share of its height
    expect((420 - 220) / rect.height).toBeCloseTo(FACE_HEIGHT);
  });

  it('shifts the frame to stay inside the photo near the edges', () => {
    const box = [0, 0.02, 0.1, 0.3]; // face in the top-left corner
    const rect = passportCropRect(box, 1280, 720);
    expect(rect.x).toBe(0);
    expect(rect.y).toBe(0);
    expect(rect.x + rect.width).toBeLessThanOrEqual(1280);
    expect(rect.y + rect.height).toBeLessThanOrEqual(720);
  });

  it('shrinks the crop, keeping 7:9, when the face is very close to the camera', () => {
    const box = [0.3, 0.1, 0.7, 0.9]; // face 576 px tall in a 720 px frame
    const rect = passportCropRect(box, 1280, 720);
    expect(rect.height).toBe(720);
    expect(rect.width).toBe(560);
    expect(rect.y).toBe(0);
  });

  it('returns null without a usable box', () => {
    expect(passportCropRect(null, 1280, 720)).toBeNull();
    expect(passportCropRect([0.1, 0.1, 0.2], 1280, 720)).toBeNull();
    expect(passportCropRect([0.5, 0.5, 0.505, 0.505], 1280, 720)).toBeNull();
    expect(passportCropRect([0.1, 0.1, 0.3, 0.4], 0, 720)).toBeNull();
  });
});

describe('centerPortraitRect', () => {
  it('takes the centre 7:9 part of a landscape frame', () => {
    expect(centerPortraitRect(1280, 720)).toEqual({ x: 360, y: 0, width: 560, height: 720 });
  });
});
