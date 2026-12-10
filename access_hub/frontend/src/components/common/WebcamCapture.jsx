import React, { useRef, useState, useEffect, useCallback } from 'react';
import { message } from 'antd';
import { openCamera } from '../../utils/camera';
import { faceService } from '../../services/faceService';
import { judgeFront } from '../../utils/faceAngles';
import { centerPortraitRect, cropToDataUrl, passportPhotoFromCanvas } from '../../utils/passportPhoto';
import { Camera as LuCamera, Check as LuCheck, CheckCircle2 as LuCheckCircle2, RefreshCw as LuRefreshCw, Square as LuSquare, Video as LuVideo } from 'lucide-react';

const dataUrlToBlob = (dataUrl) => {
  const [head, body] = dataUrl.split(',');
  const bytes = atob(body);
  const buffer = new Uint8Array(bytes.length);
  for (let i = 0; i < bytes.length; i += 1) buffer[i] = bytes.charCodeAt(i);
  return new Blob([buffer], { type: head.match(/data:([^;]+)/)?.[1] || 'image/jpeg' });
};

/**
 * faceCrop: for enrollment photos. The photo is checked (one clear face, looking straight)
 * and cropped to passport framing (head and shoulders, see utils/passportPhoto.js); a
 * photo that fails the check is not used and the camera stays on to try again.
 */
const WebcamCapture = ({ onImageCapture, onBack, faceCrop = false }) => {
  const videoRef = useRef(null);
  const canvasRef = useRef(null);
  const streamRef = useRef(null);
  const startupTimeoutRef = useRef(null);
  const streamSessionRef = useRef(0);
  const isMountedRef = useRef(true);
  const isCapturingRef = useRef(false);
  const [isStreaming, setIsStreaming] = useState(false);
  const [capturedImage, setCapturedImage] = useState(null);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState(null);
  const [checking, setChecking] = useState(false);
  const [photoProblem, setPhotoProblem] = useState(null);

  const logStreamTracks = useCallback((label, stream) => {
    if (!stream || typeof stream.getTracks !== 'function') {
      console.log(`[Webcam][${label}] no stream`);
      return;
    }

    const tracks = stream.getTracks();
    if (!tracks.length) {
      console.log(`[Webcam][${label}] stream has 0 tracks`);
      return;
    }

    console.log(
      `[Webcam][${label}] tracks:`,
      tracks.map((track) => ({
        kind: track.kind,
        id: track.id,
        enabled: track.enabled,
        muted: track.muted,
        readyState: track.readyState,
      }))
    );
  }, []);

  const stopStreamTracks = useCallback((stream, label) => {
    if (!stream || typeof stream.getTracks !== 'function') return;

    logStreamTracks(`${label}-before-stop`, stream);
    stream.getTracks().forEach((track) => {
      track.enabled = false;
      track.stop();
    });
    logStreamTracks(`${label}-after-stop`, stream);
  }, [logStreamTracks]);

  const stopWebcam = useCallback(() => {
    try {
      streamSessionRef.current += 1;

      if (startupTimeoutRef.current) {
        clearTimeout(startupTimeoutRef.current);
        startupTimeoutRef.current = null;
      }

      if (videoRef.current) {
        const videoElement = videoRef.current;
        const elementStream = videoElement.srcObject;

        stopStreamTracks(elementStream, 'video-srcObject');
        stopStreamTracks(streamRef.current, 'streamRef');

        videoElement.onloadedmetadata = null;
        videoElement.onplay = null;
        videoElement.onerror = null;

        videoElement.pause();
        videoElement.srcObject = null;
        videoElement.removeAttribute('src');
        videoElement.load();
      } else if (streamRef.current) {
        stopStreamTracks(streamRef.current, 'streamRef-no-video');
      }

      if (streamRef.current) {
        streamRef.current = null;
      }

      setTimeout(() => {
        const videoStream = videoRef.current?.srcObject;
        const refStream = streamRef.current;
        console.log('[Webcam][post-stop-check] srcObject exists:', Boolean(videoStream), 'streamRef exists:', Boolean(refStream));
        if (videoStream) logStreamTracks('post-stop-srcObject', videoStream);
        if (refStream) logStreamTracks('post-stop-streamRef', refStream);
      }, 0);

      setTimeout(() => {
        const videoStream = videoRef.current?.srcObject;
        const refStream = streamRef.current;
        console.log('[Webcam][post-stop-check-500ms] srcObject exists:', Boolean(videoStream), 'streamRef exists:', Boolean(refStream));
        if (videoStream) logStreamTracks('post-stop-500ms-srcObject', videoStream);
        if (refStream) logStreamTracks('post-stop-500ms-streamRef', refStream);
      }, 500);

      setTimeout(() => {
        const videoStream = videoRef.current?.srcObject;
        const refStream = streamRef.current;
        console.log('[Webcam][post-stop-check-1500ms] srcObject exists:', Boolean(videoStream), 'streamRef exists:', Boolean(refStream));
        if (videoStream) logStreamTracks('post-stop-1500ms-srcObject', videoStream);
        if (refStream) logStreamTracks('post-stop-1500ms-streamRef', refStream);
      }, 1500);

      if (isMountedRef.current) {
        setIsLoading(false);
        setError(null);
        setIsStreaming(false);
      } else {
        setIsStreaming(false);
      }
    } catch (stopError) {
      console.error('Error stopping webcam:', stopError);
    }
  }, [logStreamTracks, stopStreamTracks]);

  const canvasToBlob = useCallback((canvas, type = 'image/jpeg', quality = 0.95) => {
    return new Promise((resolve) => {
      canvas.toBlob((blob) => resolve(blob), type, quality);
    });
  }, []);

  const startWebcam = useCallback(async () => {
    const startSessionId = ++streamSessionRef.current;

    if (!isMountedRef.current) {
      console.log('⚠️ Component not mounted, aborting startWebcam');
      return;
    }
    
    try {
      setIsLoading(true);
      setError(null);
      setCapturedImage(null);
      
      // Check if browser supports getUserMedia
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        throw new Error('Your browser does not support camera access');
      }

      console.log('Requesting camera access...');
      
      // Stop any existing stream first
      if (streamRef.current) {
        stopStreamTracks(streamRef.current, 'existing-stream-before-start');
        streamRef.current = null;
      }

      if (videoRef.current?.srcObject && typeof videoRef.current.srcObject.getTracks === 'function') {
        stopStreamTracks(videoRef.current.srcObject, 'video-srcObject-before-start');
        videoRef.current.srcObject = null;
      }
      
      // Request permission explicitly
      const stream = await openCamera({
        video: { 
          facingMode: 'user',
          width: { ideal: 1280, min: 640 },
          height: { ideal: 720, min: 480 }
        },
        audio: false
      });
      
      console.log('Camera stream received:', stream);
      logStreamTracks('new-stream-received', stream);

      if (startSessionId !== streamSessionRef.current) {
        console.warn('[Webcam] stale getUserMedia result detected, stopping stale stream');
        stopStreamTracks(stream, 'stale-stream');
        return;
      }
      
      if (!isMountedRef.current) {
        console.log('⚠️ Component unmounted during getUserMedia, stopping stream');
        stream.getTracks().forEach(track => track.stop());
        return;
      }
      
      // Wait for video element to be available
      const waitForVideoElement = () => {
        return new Promise((resolve, reject) => {
          let attempts = 0;
          const maxAttempts = 50; // 5 seconds max
          
          const checkVideoElement = () => {
            attempts++;
            console.log(`Checking for video element, attempt ${attempts}...`);
            
            if (videoRef.current) {
              console.log('Video element found!');
              resolve(videoRef.current);
            } else if (attempts >= maxAttempts) {
              reject(new Error('Video element not found after waiting'));
            } else {
              setTimeout(checkVideoElement, 100);
            }
          };
          
          checkVideoElement();
        });
      };

      try {
        const videoElement = await waitForVideoElement();
        
        if (!isMountedRef.current) {
          console.log('⚠️ Component unmounted, stopping stream');
          stopStreamTracks(stream, 'unmounted-before-attach');
          return;
        }

        if (startSessionId !== streamSessionRef.current) {
          console.warn('[Webcam] stale stream before attach, stopping stream');
          stopStreamTracks(stream, 'stale-before-attach');
          return;
        }
        
        videoElement.srcObject = stream;
        streamRef.current = stream;
        
        console.log('Stream attached to video element');
        
        // Wait for video to be ready and playing
        videoElement.onloadedmetadata = () => {
          console.log('Video metadata loaded');
          if (videoElement && isMountedRef.current) {
            videoElement.play().then(() => {
              console.log('Video playing');
              if (isMountedRef.current) {
                setIsStreaming(true);
                setIsLoading(false);
              }
              message.success('Camera ready! Position yourself and click capture');
            }).catch(error => {
              console.error('Error playing video:', error);
              if (isMountedRef.current) {
                setError('Failed to start video playback');
                setIsLoading(false);
              }
            });
          }
        };
        
        // Fallback timeout with proper cleanup
        startupTimeoutRef.current = setTimeout(() => {
          if (!isCapturingRef.current && isMountedRef.current && videoElement && streamRef.current) {
            console.log('Fallback: Setting streaming to true');
            setIsStreaming(true);
            setIsLoading(false);
          }
        }, 3000);
        
      } catch (videoError) {
        console.error('Video element error:', videoError);
        if (isMountedRef.current) {
          setError('Failed to initialize video preview');
          setIsLoading(false);
        }
      }
    } catch (error) {
      console.error('Error accessing webcam:', error);
      let errorMessage = 'Unable to access webcam';
      
      if (error.name === 'NotAllowedError') {
        errorMessage = 'Camera permission denied. Please click the camera icon in your browser\'s address bar and allow access, then try again.';
      } else if (error.name === 'NotFoundError') {
        errorMessage = 'No camera found. Please connect a camera to your device.';
      } else if (error.name === 'NotReadableError') {
        errorMessage = 'Camera is being used by another application. Please close other camera apps and try again.';
      } else if (error.name === 'OverconstrainedError') {
        errorMessage = 'Camera settings not supported. Trying with basic settings...';
        // Try again with basic constraints
        try {
          const basicStream = await openCamera({
            video: true,
            audio: false
          });
          if (isMountedRef.current && videoRef.current && basicStream) {
            videoRef.current.srcObject = basicStream;
            streamRef.current = basicStream;
            videoRef.current.onloadedmetadata = () => {
              videoRef.current.play().then(() => {
                if (isMountedRef.current) {
                  setIsStreaming(true);
                  setIsLoading(false);
                }
                message.success('Camera ready with basic settings');
              });
            };
            return;
          } else if (!isMountedRef.current) {
            basicStream.getTracks().forEach(track => track.stop());
          }
        } catch (basicError) {
          console.error('Basic camera fallback failed:', basicError);
          errorMessage = 'Camera access failed. Please check your camera permissions.';
        }
      }
      
      if (isMountedRef.current) {
        setError(errorMessage);
        setIsLoading(false);
        message.error(errorMessage);
      }
    }
  }, [logStreamTracks, stopStreamTracks]);

  // Auto-start webcam on component mount
  useEffect(() => {
    isMountedRef.current = true;
    console.log('✨ WebcamCapture mounted');
    startWebcam();

    const handlePageClose = () => {
      stopWebcam();
    };

    window.addEventListener('beforeunload', handlePageClose);
    window.addEventListener('pagehide', handlePageClose);
    
    // Cleanup on unmount
    return () => {
      isMountedRef.current = false;
      window.removeEventListener('beforeunload', handlePageClose);
      window.removeEventListener('pagehide', handlePageClose);
      stopWebcam();
    };
  }, [startWebcam, stopWebcam]);

  const captureImage = async () => {
    if (!videoRef.current || !canvasRef.current || !isStreaming) {
      message.error('Camera not ready for capture');
      return;
    }

    try {
      isCapturingRef.current = true;
      console.log('📸 Image capture initiated - setting capturing flag');
      
      const canvas = canvasRef.current;
      const video = videoRef.current;
      const context = canvas.getContext('2d');

      // Set canvas dimensions to match video
      canvas.width = video.videoWidth;
      canvas.height = video.videoHeight;

      // Draw video frame to canvas
      context.drawImage(video, 0, 0, canvas.width, canvas.height);

      // Convert canvas to base64 + blob
      let base64Image = canvas.toDataURL('image/jpeg', 0.95);
      if (faceCrop) {
        setPhotoProblem(null);
        setChecking(true);
        let check = null;
        try {
          check = await faceService.checkPhoto(base64Image);
        } catch (checkError) {
          console.warn('[Webcam] photo check failed, keeping the centre of the frame', checkError);
        } finally {
          if (isMountedRef.current) setChecking(false);
        }
        if (!isMountedRef.current) return;
        if (check) {
          const verdict = judgeFront(check);
          if (!verdict.ok) {
            setPhotoProblem(verdict.message);
            return;
          }
          base64Image = passportPhotoFromCanvas(canvas, check);
        } else {
          // Check unavailable: keep what the portrait preview showed rather than block
          // the form; enrollment checks the face again on the server
          base64Image = cropToDataUrl(canvas, centerPortraitRect(canvas.width, canvas.height));
        }
      }
      const imageBlob = faceCrop ? dataUrlToBlob(base64Image) : await canvasToBlob(canvas, 'image/jpeg', 0.95);
      
      console.log('📸 Image captured, stopping camera and sending to parent...');
      
      // Stop webcam immediately after successful capture
      stopWebcam();
      
      // Set captured image
      setCapturedImage(base64Image);
      
      // Automatically send image to parent component
      if (onImageCapture) {
        onImageCapture(base64Image, imageBlob);
        console.log('✅ Image sent to parent component');
      }
      
      message.success('Photo captured and camera closed!');
    } catch (error) {
      console.error('Error capturing image:', error);
      message.error('Failed to capture image');
    } finally {
      isCapturingRef.current = false;
    }
  };

  const confirmImage = () => {
    if (capturedImage && onImageCapture) {
      onImageCapture(capturedImage);
      message.success('Photo confirmed and saved!');
    }
  };

  const retakeImage = () => {
    setCapturedImage(null);
    setError(null);
    setPhotoProblem(null);
    if (!isStreaming) {
      startWebcam();
    }
  };

  const handleBack = () => {
    stopWebcam();
    setCapturedImage(null);
    if (onBack) {
      onBack();
    }
  };

  return (
    <div className="flex flex-col gap-6">

      {/* Camera Preview Area */}
      <div className="relative w-full max-w-[360px] mx-auto border-2 border-dashed border-brand-300 rounded-xl overflow-hidden bg-ink-50 shadow-inner">
        <div className="aspect-[7/9] bg-gradient-to-br from-ink-800 to-ink-900 flex items-center justify-center relative">
          
          {/* Live Video Preview */}
          {(isStreaming || isLoading) && !capturedImage && (
            <>
              <video
                ref={videoRef}
                autoPlay
                playsInline
                muted
                controls={false}
                style={{ 
                  width: '100%', 
                  height: '100%', 
                  objectFit: 'cover',
                  display: isStreaming ? 'block' : 'none',
                  visibility: isStreaming ? 'visible' : 'hidden'
                }}
                onLoadedMetadata={() => console.log('Video metadata loaded from element')}
                onPlay={() => console.log('Video started playing')}
                onError={(e) => console.error('Video error:', e)}
                className="w-full h-full object-cover"
              />
              {/* Live indicator - only show when actually streaming */}
              {isStreaming && (
                <div className="absolute top-4 left-4 bg-red-500 text-white px-3 py-1 rounded-full text-xs font-semibold flex items-center gap-2 animate-pulse">
                  <div className="w-2 h-2 bg-white rounded-full"></div>
                  LIVE
                </div>
              )}
              {/* Where to put the face (passport framing) */}
              {isStreaming && faceCrop && (
                <div className="pointer-events-none absolute left-1/2 top-[42%] h-[52%] aspect-[3/4] -translate-x-1/2 -translate-y-1/2 rounded-[50%] border-2 border-dashed border-white/70" />
              )}
              {/* Capture hint - only show when streaming */}
              {isStreaming && (
                <div className="absolute bottom-4 left-1/2 transform -translate-x-1/2 bg-black bg-opacity-50 text-white px-4 py-2 rounded-lg text-sm text-center">
                  {faceCrop ? 'Look straight at the camera, face inside the oval' : 'Position yourself and click capture'}
                </div>
              )}
            </>
          )}

          {/* Captured Image Preview */}
          {capturedImage && (
            <>
              <img
                src={capturedImage}
                alt="Captured"
                className="w-full h-full object-cover"
              />
              <div className="absolute top-4 right-4 bg-green-500 text-white px-3 py-1 rounded-full text-xs font-semibold">
                <LuCheck className="ah-icon" aria-hidden="true" /> CAPTURED
              </div>
              {/* Preview hint */}
              <div className="absolute bottom-4 left-1/2 transform -translate-x-1/2 bg-black bg-opacity-70 text-white px-4 py-2 rounded-lg text-sm text-center">
                Review your photo - Confirm to save or Retake if needed
              </div>
            </>
          )}

          {/* Loading State */}
          {isLoading && (
            <div className="text-center text-white p-8">
              <div className="space-y-4">
                <div className="animate-spin w-12 h-12 border-4 border-brand-500 border-t-transparent rounded-full mx-auto"></div>
                <p className="text-lg font-semibold"><LuVideo className="ah-icon" aria-hidden="true" /> Starting Camera...</p>
                <p className="text-sm text-ink-300">Please allow camera permissions</p>
                <p className="text-xs text-ink-500">Look for permission popup in your browser</p>
              </div>
            </div>
          )}

          {/* Error State */}
          {error && !isLoading && (
            <div className="text-center text-white p-8">
              <div className="space-y-4">
                <div className="text-red-400">
                  <svg className="w-16 h-16 mx-auto mb-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-2.5L13.732 4c-.77-.833-1.964-.833-2.732 0L4.082 15.5c-.77.833.192 2.5 1.732 2.5z" />
                  </svg>
                </div>
                <p className="text-lg font-semibold text-red-400">Camera Access Required</p>
                <p className="text-sm text-red-300 whitespace-pre-line">{error}</p>
              </div>
            </div>
          )}

          {/* Initial State */}
          {!isStreaming && !capturedImage && !isLoading && !error && (
            <div className="text-center text-white p-8">
              <div className="space-y-4">
                <div className="text-brand-400">
                  <svg className="w-16 h-16 mx-auto" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M3 9a2 2 0 012-2h.93a2 2 0 001.664-.89l.812-1.22A2 2 0 0110.07 4h3.86a2 2 0 011.664.89l.812 1.22A2 2 0 0018.07 7H19a2 2 0 012 2v9a2 2 0 01-2 2H5a2 2 0 01-2-2V9z" />
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 13a3 3 0 11-6 0 3 3 0 016 0z" />
                  </svg>
                </div>
                <p className="text-xl font-semibold"><LuVideo className="ah-icon" aria-hidden="true" /> Webcam Preview</p>
                <p className="text-sm text-ink-300">Click start to begin camera preview</p>
              </div>
            </div>
          )}
        </div>
      </div>

      <canvas ref={canvasRef} className="hidden" />

      {photoProblem && (
        <p role="alert" className="-mt-2 text-center text-sm font-medium text-amber-700">{photoProblem}</p>
      )}

      {/* Action Buttons */}
      <div className="flex gap-3 justify-center flex-wrap">
        
        {/* Start Camera Button */}
        {!isStreaming && !capturedImage && !isLoading && (
          <button
            onClick={startWebcam}
            className="px-8 py-3 bg-brand-600 hover:brightness-95 text-white font-semibold rounded-xl transition-all duration-300 flex items-center gap-3 shadow-lg hover:shadow-xl transform active:scale-95"
          >
            <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 10l4.553-2.276A1 1 0 0121 8.618v6.764a1 1 0 01-1.447.894L15 14M5 18h8a2 2 0 002-2V8a2 2 0 00-2-2H5a2 2 0 00-2 2v8a2 2 0 002 2z" />
            </svg>
            <LuVideo className="ah-icon" aria-hidden="true" /> Start Camera
          </button>
        )}

        {/* Try Again Button (Error State) */}
        {error && !isLoading && (
          <button
            onClick={startWebcam}
            className="px-8 py-3 bg-red-600 hover:brightness-95 text-white font-semibold rounded-xl transition-all duration-300 flex items-center gap-3 shadow-lg hover:shadow-xl transform active:scale-95"
          >
            <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15" />
            </svg>
            <LuRefreshCw className="ah-icon" aria-hidden="true" /> Try Again
          </button>
        )}

        {/* Live Camera Controls */}
        {isStreaming && !capturedImage && (
          <>
            <button
              onClick={captureImage}
              disabled={checking}
              className="disabled:opacity-60 px-8 py-3 bg-green-600 hover:brightness-95 text-white font-semibold rounded-xl transition-all duration-300 flex items-center gap-3 shadow-lg hover:shadow-xl transform active:scale-95"
            >
              <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M3 9a2 2 0 012-2h.93a2 2 0 001.664-.89l.812-1.22A2 2 0 0110.07 4h3.86a2 2 0 011.664.89l.812 1.22A2 2 0 0118.07 7H19a2 2 0 012 2v9a2 2 0 01-2 2H5a2 2 0 01-2-2V9z" />
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 13a3 3 0 11-6 0 3 3 0 016 0z" />
              </svg>
              <LuCamera className="ah-icon" aria-hidden="true" /> {checking ? 'Checking…' : 'Capture Photo'}
            </button>
            <button
              onClick={stopWebcam}
              className="px-6 py-3 bg-ink-800 hover:brightness-95 text-white font-semibold rounded-xl transition-all duration-300 flex items-center gap-2 shadow-lg hover:shadow-xl transform active:scale-95"
            >
              <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 10h6v4H9z" />
              </svg>
              <LuSquare className="ah-icon" aria-hidden="true" /> Stop Camera
            </button>
          </>
        )}

        {/* Captured Image Controls */}
        {capturedImage && (
          <>
            <button
              onClick={confirmImage}
              className="px-8 py-3 bg-green-600 hover:brightness-95 text-white font-semibold rounded-xl transition-all duration-300 flex items-center gap-3 shadow-lg hover:shadow-xl transform active:scale-95"
            >
              <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M5 13l4 4L19 7" />
              </svg>
              <LuCheckCircle2 className="ah-icon" aria-hidden="true" /> Use This Photo
            </button>
            <button
              onClick={retakeImage}
              className="px-6 py-3 bg-amber-500 hover:brightness-95 text-white font-semibold rounded-xl transition-all duration-300 flex items-center gap-3 shadow-lg hover:shadow-xl transform active:scale-95"
            >
              <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15" />
              </svg>
              <LuRefreshCw className="ah-icon" aria-hidden="true" /> Retake Photo
            </button>
          </>
        )}
      </div>

      {onBack && (
        <div className="pt-2 flex">
          <button
            onClick={handleBack}
            className="flex  gap-2 px-5 py-2.5 text-ink-600 hover:text-ink-800 hover:bg-ink-100 rounded-lg transition-all duration-300"
          >
            <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 19l-7-7 7-7" />
            </svg>
            Back
          </button>
        </div>
      )}
    </div>
  );
};

export default WebcamCapture;
