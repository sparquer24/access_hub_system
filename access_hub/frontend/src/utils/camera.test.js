import { openCamera, stopAllCameras, stopCamera } from './camera';

const fakeStream = () => {
  const track = { readyState: 'live', stop: jest.fn(function stop() { this.readyState = 'ended'; }) };
  return { track, getTracks: () => [track] };
};

describe('camera helper', () => {
  let streams;

  beforeEach(() => {
    streams = [];
    Object.defineProperty(global.navigator, 'mediaDevices', {
      configurable: true,
      value: {
        getUserMedia: jest.fn(async () => {
          const s = fakeStream();
          streams.push(s);
          return s;
        }),
      },
    });
    stopAllCameras();
  });

  test('stopAllCameras stops every open camera (popup closed while its webcam is still mounted)', async () => {
    await openCamera({ video: true });
    await openCamera({ video: true });
    stopAllCameras();
    expect(streams.map((s) => s.track.readyState)).toEqual(['ended', 'ended']);
  });

  test('stopCamera stops one stream and tolerates none', async () => {
    const a = await openCamera({ video: true });
    const b = await openCamera({ video: true });
    stopCamera(a);
    stopCamera(null);
    expect(a.track.readyState).toBe('ended');
    expect(b.track.readyState).toBe('live');
  });

  test('a stream its owner already stopped is not stopped twice', async () => {
    const a = await openCamera({ video: true });
    a.track.stop();
    await openCamera({ video: true });
    stopAllCameras();
    expect(a.track.stop).toHaveBeenCalledTimes(1);
  });

  test('passes constraints to getUserMedia', async () => {
    const constraints = { video: { width: { ideal: 1280 } }, audio: false };
    await openCamera(constraints);
    expect(navigator.mediaDevices.getUserMedia).toHaveBeenCalledWith(constraints);
  });
});
