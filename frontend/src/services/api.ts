import { UserSession, ExamData, CandidateStatus } from "../types";

const API_BASE = "/api";

function getAuthHeaders(): HeadersInit {
  const token = localStorage.getItem("assess_token");
  const headers: HeadersInit = {
    "Content-Type": "application/json",
  };
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }
  return headers;
}

export function getStoredDeviceToken(): string | null {
  return localStorage.getItem("assess_device_token");
}

export function setStoredDeviceToken(token: string): void {
  localStorage.setItem("assess_device_token", token);
}

const RETRYABLE_STATUSES = new Set([408, 425, 429, 500, 502, 503, 504, 520, 521, 522, 523, 524]);

async function fetchWithRetry(
  url: string,
  options: RequestInit = {},
  config: { retries?: number; timeoutMs?: number; baseDelayMs?: number } = {}
): Promise<Response> {
  const { retries = 4, timeoutMs = 15000, baseDelayMs = 450 } = config;
  let lastErr: any = null;

  for (let attempt = 0; attempt <= retries; attempt++) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs);
    try {
      const res = await fetch(url, { ...options, signal: controller.signal });
      clearTimeout(timer);

      if (!RETRYABLE_STATUSES.has(res.status) || attempt === retries) {
        return res;
      }

      // Honor Retry-After if provided, else exponential backoff with jitter
      const retryAfter = Number(res.headers.get("Retry-After"));
      const delay = !Number.isNaN(retryAfter) && retryAfter > 0
        ? Math.min(retryAfter * 1000, 8000)
        : Math.min(baseDelayMs * Math.pow(2, attempt) + Math.random() * 400, 6000);
      await new Promise((r) => setTimeout(r, delay));
    } catch (err) {
      clearTimeout(timer);
      lastErr = err;
      if (attempt === retries) {
        throw err;
      }
      const delay = Math.min(baseDelayMs * Math.pow(2, attempt) + Math.random() * 400, 6000);
      await new Promise((r) => setTimeout(r, delay));
    }
  }
  throw lastErr || new Error("Network request failed");
}

export const api = {
  async lookup(employeeCode: string): Promise<{ requires_pin: boolean }> {
    const res = await fetch(`${API_BASE}/auth/lookup`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ employee_code: employeeCode }),
    });
    if (!res.ok) throw new Error("Lookup failed");
    return res.json();
  },

  async login(
    employeeCode: string,
    fullName: string,
    pin?: string,
    department: string = "HR",
    extraProfile?: {
      current_department?: string;
      current_post?: string;
      mobile_number?: string;
      target_post?: string;
    }
  ): Promise<UserSession> {
    const deviceToken = getStoredDeviceToken();
    const deviceInfo = {
      userAgent: navigator.userAgent,
      platform: navigator.platform,
      screenWidth: window.screen.width,
      screenHeight: window.screen.height,
      ...(extraProfile || {}),
    };

    const res = await fetch(`${API_BASE}/auth/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        employee_code: employeeCode,
        full_name: fullName,
        pin: pin || undefined,
        department: department,
        device_token: deviceToken || undefined,
        device_info: deviceInfo,
        current_department: extraProfile?.current_department,
        current_post: extraProfile?.current_post,
        mobile_number: extraProfile?.mobile_number,
        target_post: extraProfile?.target_post,
      }),
    });

    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.detail || "Authentication failed");
    }

    if (data.device_token) {
      setStoredDeviceToken(data.device_token);
    }
    localStorage.setItem("assess_token", data.access_token);
    localStorage.setItem("assess_role", data.role);
    localStorage.setItem("assess_emp_code", data.employee_code);
    localStorage.setItem("assess_full_name", data.full_name);

    return {
      accessToken: data.access_token,
      role: data.role,
      employeeCode: data.employee_code,
      fullName: data.full_name,
      deviceToken: data.device_token,
      attemptId: data.attempt_id,
    };
  },

  async getStatus(): Promise<CandidateStatus> {
    const res = await fetchWithRetry(`${API_BASE}/candidate/status`, {
      headers: getAuthHeaders(),
    });
    if (!res.ok) {
      let detail = "Failed to fetch status";
      try {
        const err = await res.json();
        detail = err.detail || detail;
      } catch {}
      throw new Error(detail);
    }
    const data = await res.json();
    return {
      employeeCode: data.employee_code,
      fullName: data.full_name,
      consentAt: data.consent_at,
      status: data.status,
      startedAt: data.started_at,
      deadlineAt: data.deadline_at,
      remainingSeconds: data.remaining_seconds,
      warningCount: data.warning_count,
      showScore: data.show_score,
      score: data.score,
      totalMarks: data.total_marks,
      percentage: data.percentage,
      band: data.band,
      result: data.result,
      correctCount: data.correct_count,
      wrongCount: data.wrong_count,
      unansweredCount: data.unanswered_count,
      timeTakenFormatted: data.time_taken_formatted,
    };
  },

  async giveConsent(): Promise<{ message: string; consent_at: string }> {
    const res = await fetchWithRetry(`${API_BASE}/candidate/consent`, {
      method: "POST",
      headers: getAuthHeaders(),
      body: JSON.stringify({ consent: true }),
    });
    if (!res.ok) {
      let detail = "Failed to record consent";
      try {
        const err = await res.json();
        detail = err.detail || detail;
      } catch {}
      throw new Error(detail);
    }
    return res.json();
  },

  async getExam(): Promise<ExamData> {
    const res = await fetchWithRetry(`${API_BASE}/candidate/exam`, {
      headers: getAuthHeaders(),
    });
    if (!res.ok) {
      let detail = "Failed to load exam";
      try {
        const err = await res.json();
        detail = err.detail || detail;
      } catch {}
      throw new Error(detail);
    }
    const data = await res.json();
    return {
      assessmentTitle: data.assessment_title,
      durationMinutes: data.duration_minutes,
      remainingSeconds: data.remaining_seconds,
      startedAt: data.started_at,
      deadlineAt: data.deadline_at,
      sections: data.sections.map((s: any) => ({
        id: s.id,
        name: s.name,
        sortOrder: s.sort_order,
        questionCount: s.question_count,
      })),
      questions: data.questions.map((q: any) => ({
        id: q.id,
        displayNumber: q.display_number,
        sourceNumber: q.source_number,
        stem: q.stem,
        marks: q.marks,
        sectionId: q.section_id,
        sectionName: q.section_name,
        options: q.options.map((o: any) => ({
          id: o.id,
          label: o.label,
          text: o.text,
        })),
      })),
      answers: data.answers || {},
      text_answers: data.text_answers || {},
      flagged: data.flagged || {},
      warningCount: data.warning_count,
      status: data.status,
    };
  },

  async saveAnswer(
    questionId: number,
    optionId?: number | null,
    flagged?: boolean,
    textAnswer?: string | null
  ): Promise<{ status: string; remaining_seconds: number }> {
    const res = await fetchWithRetry(
      `${API_BASE}/candidate/answer`,
      {
        method: "POST",
        headers: getAuthHeaders(),
        body: JSON.stringify({
          question_id: questionId,
          option_id: optionId === undefined ? undefined : optionId,
          text_answer: textAnswer === undefined ? undefined : textAnswer,
          flagged: flagged === undefined ? undefined : flagged,
        }),
      },
      { retries: 3, timeoutMs: 12000, baseDelayMs: 350 }
    );
    if (!res.ok) {
      let detail = "Failed to save answer";
      try {
        const err = await res.json();
        detail = err.detail || detail;
      } catch {}
      throw new Error(detail);
    }
    return res.json();
  },

  async submitExam(
    answers?: Record<string, number | null>,
    textAnswers?: Record<string, string>
  ): Promise<any> {
    const res = await fetchWithRetry(
      `${API_BASE}/candidate/submit`,
      {
        method: "POST",
        headers: { ...getAuthHeaders(), "Content-Type": "application/json" },
        body: JSON.stringify({ answers: answers || {}, text_answers: textAnswers || {} }),
      },
      { retries: 6, timeoutMs: 20000, baseDelayMs: 500 }
    );
    if (!res.ok) {
      let detail = `Submission failed (${res.status})`;
      try {
        const err = await res.json();
        detail = err.detail || detail;
      } catch {}
      throw new Error(detail);
    }
    return res.json();
  },

  logout(): void {
    localStorage.removeItem("assess_token");
    localStorage.removeItem("assess_role");
    localStorage.removeItem("assess_emp_code");
    localStorage.removeItem("assess_full_name");
  },
};
