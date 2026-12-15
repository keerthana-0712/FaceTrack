import * as faceapi from '@vladmandic/face-api';
import type { Student } from '../types';

let modelsLoaded = false;
let loadingPromise: Promise<boolean> | null = null;

export async function loadFaceModels(): Promise<boolean> {
  if (modelsLoaded) return true;
  if (loadingPromise) return loadingPromise;

  loadingPromise = (async () => {
    try {
      await Promise.all([
        faceapi.nets.tinyFaceDetector.loadFromUri('/models'),
        faceapi.nets.ssdMobilenetv1.loadFromUri('/models'),
        faceapi.nets.faceLandmark68Net.loadFromUri('/models'),
        faceapi.nets.faceRecognitionNet.loadFromUri('/models'),
      ]);
      modelsLoaded = true;
      return true;
    } catch (err) {
      console.warn('[faceEngine] Local model load failed, falling back to CDN:', err);
      try {
        const cdn = 'https://cdn.jsdelivr.net/npm/@vladmandic/face-api@1.7.15/model';
        await Promise.all([
          faceapi.nets.tinyFaceDetector.loadFromUri(cdn),
          faceapi.nets.faceLandmark68Net.loadFromUri(cdn),
          faceapi.nets.faceRecognitionNet.loadFromUri(cdn),
        ]);
        modelsLoaded = true;
        return true;
      } catch {
        return false;
      }
    }
  })();

  return loadingPromise;
}

export function isFaceEngineReady(): boolean {
  return modelsLoaded;
}

export function buildMultiAngleMatcher(students: Student[], distanceThreshold = 0.5): faceapi.FaceMatcher | null {
  const labeled: faceapi.LabeledFaceDescriptors[] = [];
  for (const s of students) {
    if (!s.face) continue;
    const rawList: number[][] = [];
    if (Array.isArray(s.face.descriptors) && s.face.descriptors.length > 0) {
      for (const d of s.face.descriptors) {
        if (Array.isArray(d) && d.length === 128) rawList.push(d);
      }
    }
    if (rawList.length === 0 && Array.isArray(s.face.descriptor) && s.face.descriptor.length === 128) {
      rawList.push(s.face.descriptor);
    }
    if (rawList.length > 0) {
      labeled.push(
        new faceapi.LabeledFaceDescriptors(
          `${s.id}|${s.name}`,
          rawList.map((arr) => new Float32Array(arr))
        )
      );
    }
  }
  if (labeled.length === 0) return null;
  return new faceapi.FaceMatcher(labeled, distanceThreshold);
}

export async function extractDescriptorFromDataUrl(dataUrl: string): Promise<number[] | null> {
  const ok = await loadFaceModels();
  if (!ok) return null;

  const img = new Image();
  img.src = dataUrl;
  await new Promise<void>((resolve) => {
    img.onload = () => resolve();
    img.onerror = () => resolve();
  });

  let det = await faceapi
    .detectSingleFace(img, new faceapi.TinyFaceDetectorOptions({ inputSize: 512, scoreThreshold: 0.4 }))
    .withFaceLandmarks()
    .withFaceDescriptor();

  if (!det) {
    det = await faceapi
      .detectSingleFace(img, new faceapi.SsdMobilenetv1Options({ minConfidence: 0.4 }))
      .withFaceLandmarks()
      .withFaceDescriptor();
  }
  return det ? Array.from(det.descriptor) : null;
}

export function euclideanDistance(a: number[], b: number[]): number {
  return faceapi.euclideanDistance(new Float32Array(a), new Float32Array(b));
}

function eyeAspectRatio(pts: faceapi.Point[]): number {
  const dist = (p1: faceapi.Point, p2: faceapi.Point) => Math.hypot(p1.x - p2.x, p1.y - p2.y);
  const v1 = dist(pts[1], pts[5]);
  const v2 = dist(pts[2], pts[4]);
  const h = dist(pts[0], pts[3]) || 1;
  return (v1 + v2) / (2 * h);
}

export class LivenessTracker {
  private prevNose: { x: number; y: number } | null = null;
  private blinkObserved = false;
  private motionSamples: number[] = [];
  private earHistory: number[] = [];

  reset() {
    this.prevNose = null;
    this.blinkObserved = false;
    this.motionSamples = [];
    this.earHistory = [];
  }

  evaluate(landmarks: faceapi.FaceLandmarks68): { score: number; blinkDetected: boolean; motionDelta: number; ear: number } {
    const leftEye = landmarks.getLeftEye();
    const rightEye = landmarks.getRightEye();
    const ear = (eyeAspectRatio(leftEye) + eyeAspectRatio(rightEye)) / 2;
    this.earHistory.push(ear);
    if (this.earHistory.length > 15) this.earHistory.shift();

    // Detect natural blink dip or variance in EAR
    const minEar = Math.min(...this.earHistory);
    const maxEar = Math.max(...this.earHistory);
    if (maxEar - minEar > 0.045 || minEar < 0.21) {
      this.blinkObserved = true;
    }

    const nose = landmarks.getNose()[3];
    let delta = 0;
    if (this.prevNose) {
      delta = Math.hypot(nose.x - this.prevNose.x, nose.y - this.prevNose.y);
      this.motionSamples.push(delta);
      if (this.motionSamples.length > 15) this.motionSamples.shift();
    }
    this.prevNose = { x: nose.x, y: nose.y };

    const avgMotion = this.motionSamples.length
      ? this.motionSamples.reduce((a, b) => a + b, 0) / this.motionSamples.length
      : 0;

    // Score combines landmark geometry confidence (0.4 baseline) + natural micro-motion + blink
    let score = 0.4;
    if (avgMotion > 0.35 && avgMotion < 40) score += 0.3;
    else if (avgMotion > 0.1) score += 0.15;
    if (this.blinkObserved) score += 0.3;
    score = Math.min(1, Math.max(0, Number(score.toFixed(2))));

    return {
      score,
      blinkDetected: this.blinkObserved,
      motionDelta: Number(avgMotion.toFixed(2)),
      ear: Number(ear.toFixed(3)),
    };
  }
}

export async function detectMultiFaces(videoEl: HTMLVideoElement) {
  if (!modelsLoaded || videoEl.readyState < 2 || videoEl.videoWidth === 0) return [];
  const opts = new faceapi.TinyFaceDetectorOptions({ inputSize: 512, scoreThreshold: 0.45 });
  // Detects up to 10+ simultaneous faces in one frame
  return await faceapi.detectAllFaces(videoEl, opts).withFaceLandmarks().withFaceDescriptors();
}
