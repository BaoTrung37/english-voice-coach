import type {
  EvaluationListItem,
  EvaluationRecord,
  HealthResponse,
  ReEvaluatePayload,
} from '../types/evaluation';

export async function parseErrorMessage(response: Response): Promise<string> {
  const fallback = `Yêu cầu thất bại (${response.status} ${response.statusText})`;
  try {
    const contentType = response.headers.get('content-type') || '';
    if (contentType.includes('application/json')) {
      const data = await response.json();
      if (typeof data?.detail === 'string') {
        return data.detail;
      }
      if (Array.isArray(data?.detail)) {
        return data.detail
          .map((item: { msg?: string }) => item?.msg || JSON.stringify(item))
          .join('; ');
      }
      if (typeof data?.message === 'string') {
        return data.message;
      }
    }
    const text = await response.text();
    return text.trim() || fallback;
  } catch {
    return fallback;
  }
}

export async function requestJson<T>(input: RequestInfo | URL, init?: RequestInit): Promise<T> {
  const response = await fetch(input, init);
  if (!response.ok) {
    throw new Error(await parseErrorMessage(response));
  }
  return response.json() as Promise<T>;
}

export async function getHealth(): Promise<HealthResponse> {
  return requestJson<HealthResponse>('/api/health');
}

export async function createEvaluation(formData: FormData): Promise<EvaluationRecord> {
  return requestJson<EvaluationRecord>('/api/evaluations', {
    method: 'POST',
    body: formData,
  });
}

export async function getEvaluation(id: string): Promise<EvaluationRecord> {
  return requestJson<EvaluationRecord>(`/api/evaluations/${encodeURIComponent(id)}`);
}

export async function listEvaluations(q?: string): Promise<EvaluationListItem[]> {
  const params = new URLSearchParams();
  if (q && q.trim().length > 0) {
    params.set('q', q.trim());
  }
  const query = params.toString();
  const url = query ? `/api/evaluations?${query}` : '/api/evaluations';
  return requestJson<EvaluationListItem[]>(url);
}

export async function reEvaluate(
  id: string,
  payload: ReEvaluatePayload
): Promise<EvaluationRecord> {
  return requestJson<EvaluationRecord>(`/api/evaluations/${encodeURIComponent(id)}/re-evaluate`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(payload),
  });
}

export async function deleteEvaluation(id: string): Promise<void> {
  const response = await fetch(`/api/evaluations/${encodeURIComponent(id)}`, {
    method: 'DELETE',
  });
  if (!response.ok) {
    throw new Error(await parseErrorMessage(response));
  }
}

export function getAudioUrl(id: string): string {
  return `/api/evaluations/${encodeURIComponent(id)}/audio`;
}
