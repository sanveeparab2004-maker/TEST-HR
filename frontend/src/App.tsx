import React, { useState, useEffect } from "react";
import { UserSession, CandidateStatus, ExamData } from "./types";
import { Navbar } from "./components/Navbar";
import { LoginPage } from "./components/LoginPage";
import { RulesConsentPage } from "./components/RulesConsentPage";
import { SystemCheckPage } from "./components/SystemCheckPage";
import { ExamScreen } from "./components/ExamScreen";
import { SubmissionSuccessPage } from "./components/SubmissionSuccessPage";
import { AdminConsole } from "./components/AdminConsole";
import { EjectedRestartPage } from "./components/EjectedRestartPage";
import { api } from "./services/api";
import { Language, getInitialLanguage, setStoredLanguage } from "./utils/language";

type AppStage = "LOGIN" | "RULES_CONSENT" | "SYSTEM_CHECK" | "EXAM" | "COMPLETED" | "STAFF" | "EJECTED";

export const App: React.FC = () => {
  const [session, setSession] = useState<UserSession | null>(null);
  const [stage, setStage] = useState<AppStage>("LOGIN");
  const [candidateStatus, setCandidateStatus] = useState<CandidateStatus | null>(null);
  const [examData, setExamData] = useState<ExamData | null>(null);
  const [mediaStream, setMediaStream] = useState<MediaStream | null>(null);
  const [ejectionInfo, setEjectionInfo] = useState<{ message?: string; kind?: string } | null>(null);
  const [loading, setLoading] = useState(true);
  const [language, setLanguage] = useState<Language>(getInitialLanguage());

  const handleLanguageChange = (lang: Language) => {
    setLanguage(lang);
    setStoredLanguage(lang);
  };

  // Restore session from localStorage on mount
  useEffect(() => {
    const token = localStorage.getItem("assess_token");
    const role = localStorage.getItem("assess_role") as any;
    const code = localStorage.getItem("assess_emp_code");
    const name = localStorage.getItem("assess_full_name");

    if (token && role && code && name) {
      const restoredSession: UserSession = {
        accessToken: token,
        role: role,
        employeeCode: code,
        fullName: name,
      };
      setSession(restoredSession);

      if (role === "MONITOR" || role === "ADMIN") {
        setStage("STAFF");
        setLoading(false);
      } else {
        // Fetch candidate status
        api.getStatus()
          .then((st) => {
            setCandidateStatus(st);
            if (st.status === "SUBMITTED" || st.status === "AUTO_SUBMITTED") {
              setStage("COMPLETED");
            } else if (!st.consentAt) {
              setStage("RULES_CONSENT");
            } else {
              setStage("SYSTEM_CHECK");
            }
          })
          .catch(() => {
            // Token expired or invalid
            api.logout();
            setSession(null);
            setStage("LOGIN");
          })
          .finally(() => setLoading(false));
      }
    } else {
      setLoading(false);
    }
  }, []);

  const handleLoginSuccess = async (user: UserSession) => {
    setSession(user);
    if (user.role === "MONITOR" || user.role === "ADMIN") {
      setStage("STAFF");
    } else {
      try {
        const st = await api.getStatus();
        setCandidateStatus(st);
        if (st.status === "SUBMITTED" || st.status === "AUTO_SUBMITTED") {
          setStage("COMPLETED");
        } else if (!st.consentAt) {
          setStage("RULES_CONSENT");
        } else {
          setStage("SYSTEM_CHECK");
        }
      } catch (e) {
        setStage("RULES_CONSENT");
      }
    }
  };

  const handleConsentGiven = () => {
    setStage("SYSTEM_CHECK");
  };

  const handleSystemCheckComplete = async (stream: MediaStream) => {
    setMediaStream(stream);
    try {
      const exam = await api.getExam();
      setExamData(exam);
      setStage("EXAM");
    } catch (err: any) {
      alert("Failed to start assessment: " + (err.message || "Unknown error"));
    }
  };

  const handleExamSubmitted = async (submitResult?: any) => {
    if (mediaStream) {
      mediaStream.getTracks().forEach((track) => track.stop());
    }
    if (submitResult && (submitResult.show_score !== undefined || submitResult.showScore !== undefined)) {
      setCandidateStatus((prev) => ({
        employeeCode: submitResult.employeeCode || prev?.employeeCode || session?.employeeCode || "",
        fullName: submitResult.fullName || prev?.fullName || session?.fullName || "",
        consentAt: prev?.consentAt || new Date().toISOString(),
        status: "SUBMITTED",
        startedAt: prev?.startedAt || null,
        deadlineAt: prev?.deadlineAt || null,
        remainingSeconds: 0,
        warningCount: prev?.warningCount || 0,
        showScore: submitResult.show_score ?? submitResult.showScore ?? true,
        score: submitResult.score,
        totalMarks: submitResult.total_marks ?? submitResult.totalMarks,
        percentage: submitResult.percentage,
        band: submitResult.band,
        result: submitResult.result,
        correctCount: submitResult.correct_count ?? submitResult.correctCount,
        wrongCount: submitResult.wrong_count ?? submitResult.wrongCount,
        unansweredCount: submitResult.unanswered_count ?? submitResult.unansweredCount,
        timeTakenFormatted: submitResult.time_taken_formatted ?? submitResult.timeTakenFormatted,
      }));
      setStage("COMPLETED");
      return;
    }
    try {
      const st = await api.getStatus();
      setCandidateStatus(st);
    } catch {}
    setStage("COMPLETED");
  };

  const handleCandidateEjected = (message: string, kind: string) => {
    setEjectionInfo({ message, kind });
    setStage("EJECTED");
  };

  const handleRestartWithShuffledQuestions = async () => {
    try {
      setLoading(true);
      const freshExam = await api.getExam();
      setExamData(freshExam);
      setEjectionInfo(null);
      setStage("EXAM");
    } catch (err: any) {
      alert("Failed to reload restarted exam: " + (err.message || "Unknown error"));
    } finally {
      setLoading(false);
    }
  };

  const handleLogout = () => {
    if (mediaStream) {
      mediaStream.getTracks().forEach((t) => t.stop());
    }
    api.logout();
    setSession(null);
    setCandidateStatus(null);
    setExamData(null);
    setStage("LOGIN");
  };

  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-50">
        <div className="text-center space-y-3">
          <div className="w-8 h-8 border-3 border-brand-600 border-t-transparent rounded-full animate-spin mx-auto"></div>
          <p className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
            Loading Assessment Portal...
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen flex flex-col bg-slate-50 text-slate-900">
      {stage !== "EXAM" && stage !== "EJECTED" && (
        <Navbar
          user={session}
          onLogout={session ? handleLogout : undefined}
          examTitle={examData?.assessmentTitle}
          language={language}
          onLanguageChange={handleLanguageChange}
        />
      )}

      {stage === "LOGIN" && <LoginPage onLoginSuccess={handleLoginSuccess} />}

      {stage === "RULES_CONSENT" && session && (
        <RulesConsentPage user={session} onConsentGiven={handleConsentGiven} />
      )}

      {stage === "SYSTEM_CHECK" && session && (
        <SystemCheckPage
          user={session}
          onSystemCheckComplete={handleSystemCheckComplete}
        />
      )}

      {stage === "EXAM" && session && examData && (
        <ExamScreen
          user={session}
          examData={examData}
          stream={mediaStream}
          onSubmitted={handleExamSubmitted}
          language={language}
          onLanguageChange={handleLanguageChange}
          onEjected={handleCandidateEjected}
        />
      )}

      {stage === "EJECTED" && session && (
        <EjectedRestartPage
          user={session}
          ejectionInfo={ejectionInfo}
          onRestartTest={handleRestartWithShuffledQuestions}
          language={language}
        />
      )}

      {stage === "COMPLETED" && session && (
        <SubmissionSuccessPage
          user={session}
          status={candidateStatus}
          onLogout={handleLogout}
        />
      )}

      {stage === "STAFF" && session && (
        <AdminConsole user={session} onLogout={handleLogout} />
      )}
    </div>
  );
};
