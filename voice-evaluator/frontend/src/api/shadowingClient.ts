import { parseErrorMessage, requestJson } from './client';
import type {
  CreateTextMaterialPayload,
  CreateYouTubeMaterialPayload,
  ShadowingAttemptListItem,
  ShadowingAttemptRecord,
  ShadowingMaterialListItem,
  ShadowingMaterialRecord,
} from '../types/shadowing';

export async function createYouTubeMaterial(
  payload: CreateYouTubeMaterialPayload
): Promise<ShadowingMaterialRecord> {
  return requestJson<ShadowingMaterialRecord>('/api/shadowing/materials/youtube', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
}

export async function createTextMaterial(
  payload: CreateTextMaterialPayload
): Promise<ShadowingMaterialRecord> {
  return requestJson<ShadowingMaterialRecord>('/api/shadowing/materials/text', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
}

export async function createAudioMaterial(
  formData: FormData
): Promise<ShadowingMaterialRecord> {
  return requestJson<ShadowingMaterialRecord>('/api/shadowing/materials/audio', {
    method: 'POST',
    body: formData,
  });
}

export async function listMaterials(): Promise<ShadowingMaterialListItem[]> {
  return requestJson<ShadowingMaterialListItem[]>('/api/shadowing/materials');
}

export async function getMaterial(id: string): Promise<ShadowingMaterialRecord> {
  return requestJson<ShadowingMaterialRecord>(
    `/api/shadowing/materials/${encodeURIComponent(id)}`
  );
}

export async function updateSentence(
  materialId: string,
  sentenceIndex: number,
  text: string
): Promise<ShadowingMaterialRecord> {
  return requestJson<ShadowingMaterialRecord>(
    `/api/shadowing/materials/${encodeURIComponent(materialId)}/sentences/${sentenceIndex}`,
    {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text }),
    }
  );
}

export async function deleteMaterial(id: string): Promise<void> {
  const response = await fetch(`/api/shadowing/materials/${encodeURIComponent(id)}`, {
    method: 'DELETE',
  });
  if (!response.ok) {
    throw new Error(await parseErrorMessage(response));
  }
}

export function getMaterialAudioUrl(id: string): string {
  return `/api/shadowing/materials/${encodeURIComponent(id)}/audio`;
}

export async function createAttempt(
  materialId: string,
  formData: FormData
): Promise<ShadowingAttemptRecord> {
  return requestJson<ShadowingAttemptRecord>(
    `/api/shadowing/materials/${encodeURIComponent(materialId)}/attempts`,
    {
      method: 'POST',
      body: formData,
    }
  );
}

export async function listAttempts(materialId: string): Promise<ShadowingAttemptListItem[]> {
  return requestJson<ShadowingAttemptListItem[]>(
    `/api/shadowing/materials/${encodeURIComponent(materialId)}/attempts`
  );
}

export async function getAttempt(attemptId: string): Promise<ShadowingAttemptRecord> {
  return requestJson<ShadowingAttemptRecord>(
    `/api/shadowing/attempts/${encodeURIComponent(attemptId)}`
  );
}

export async function deleteAttempt(attemptId: string): Promise<void> {
  const response = await fetch(`/api/shadowing/attempts/${encodeURIComponent(attemptId)}`, {
    method: 'DELETE',
  });
  if (!response.ok) {
    throw new Error(await parseErrorMessage(response));
  }
}

export function getAttemptAudioUrl(attemptId: string): string {
  return `/api/shadowing/attempts/${encodeURIComponent(attemptId)}/audio`;
}
