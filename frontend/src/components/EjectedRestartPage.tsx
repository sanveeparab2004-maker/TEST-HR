import React, { useState, useEffect } from "react";
import { AlertOctagon, RotateCcw, Shuffle, Clock, CheckCircle2, ShieldAlert, ArrowRight, Shield } from "lucide-react";
import { UserSession } from "../types";
import { Language } from "../utils/language";

interface EjectedRestartPageProps {
  user: UserSession;
  ejectionInfo?: {
    message?: string;
    kind?: string;
  } | null;
  onRestartTest: () => void;
  language: Language;
}

export const EjectedRestartPage: React.FC<EjectedRestartPageProps> = ({
  user,
  ejectionInfo,
  onRestartTest,
  language,
}) => {
  const [countdown, setCountdown] = useState(3);
  const [canProceed, setCanProceed] = useState(false);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    const timer = setInterval(() => {
      setCountdown((prev) => {
        if (prev <= 1) {
          clearInterval(timer);
          setCanProceed(true);
          return 0;
        }
        return prev - 1;
      });
    }, 1000);
    return () => clearInterval(timer);
  }, []);

  const handleStart = async () => {
    if (!canProceed || loading) return;
    setLoading(true);
    try {
      await onRestartTest();
    } finally {
      setLoading(false);
    }
  };

  const getFriendlyKind = (k?: string) => {
    if (!k) return "सुरक्षा नियमांचे उल्लंघन (Security Policy Violation)";
    switch (k.toUpperCase()) {
      case "TAB_SWITCH":
        return "विंडो किंवा टॅब बदलणे (Browser Tab Switch / Window Blur)";
      case "WINDOW_BLUR":
        return "विंडो फोकस गमावणे (Alt-Tab / Window Unfocused)";
      case "FULLSCREEN_EXIT":
        return "फुलस्क्रीन मोडमधून बाहेर पडणे (Exited Fullscreen)";
      case "NO_FACE":
      case "FACE_MISSING":
        return "कॅमेरा समोर चेहरा न दिसणे (Face Not Detected)";
      case "MULTIPLE_FACES":
        return "एकापेक्षा जास्त चेहरे दिसणे (Multiple Faces Detected)";
      default:
        return k;
    }
  };

  return (
    <div className="min-h-screen bg-slate-950 text-white flex flex-col justify-between selection:bg-rose-500 selection:text-white font-sans">
      {/* Top Header */}
      <header className="h-16 border-b border-rose-950/60 bg-slate-900/80 px-6 flex items-center justify-between backdrop-blur-md">
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-xl bg-rose-600/20 border border-rose-500/30 flex items-center justify-center text-rose-400">
            <ShieldAlert className="w-5 h-5" />
          </div>
          <div>
            <h1 className="text-xs sm:text-sm font-bold text-white tracking-wide">
              CS Creative Solutions • Security Ejection Notification
            </h1>
            <p className="text-[11px] text-slate-400">
              Candidate: <strong className="text-slate-200">{user.fullName}</strong> ({user.employeeCode})
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <span className="px-2.5 py-1 rounded-full bg-rose-500/20 text-rose-300 text-[10px] font-mono border border-rose-500/40 uppercase tracking-widest font-bold animate-pulse">
            EJECTED
          </span>
        </div>
      </header>

      {/* Main Ejection Content Card */}
      <main className="flex-1 flex items-center justify-center p-4 sm:p-6 my-auto">
        <div className="max-w-2xl w-full bg-slate-900/90 border-2 border-rose-600/70 rounded-3xl p-6 sm:p-10 shadow-2xl shadow-rose-950/50 space-y-6 animate-fadeIn">
          
          {/* Hero Alert Title */}
          <div className="text-center space-y-3">
            <div className="w-16 h-16 rounded-2xl bg-rose-600/20 border-2 border-rose-500/60 flex items-center justify-center text-rose-500 mx-auto shadow-lg shadow-rose-600/30">
              <AlertOctagon className="w-9 h-9 animate-bounce" />
            </div>
            <div className="space-y-1">
              <span className="inline-block px-3 py-1 rounded-full bg-rose-950 text-rose-400 border border-rose-800 text-[11px] font-mono font-bold tracking-wider uppercase">
                ५ चेतावण्यांची मर्यादा संपली • 5 Warnings Limit Exceeded
              </span>
              <h2 className="text-2xl sm:text-3xl font-extrabold text-white tracking-tight">
                परीक्षा कक्षातून बाहेर काढण्यात आले आहे
              </h2>
              <p className="text-rose-400 text-xs sm:text-sm font-semibold uppercase tracking-wider">
                You have been thrown out of the active test session
              </p>
            </div>
          </div>

          {/* Reason Badge Card */}
          <div className="p-4 rounded-2xl bg-rose-950/40 border border-rose-900/80 space-y-2 text-xs sm:text-sm">
            <div className="flex items-center justify-between text-slate-400 border-b border-rose-900/60 pb-2">
              <span className="font-semibold text-slate-300">कारवाई / Enforcement Action:</span>
              <span className="font-mono text-rose-400 font-bold">तात्काळ निष्कासन (Immediate Ejection)</span>
            </div>
            <div className="flex items-center justify-between text-slate-400 pt-1">
              <span className="font-semibold text-slate-300">उल्लंघन प्रकार / Trigger Reason:</span>
              <span className="text-rose-300 font-semibold">{getFriendlyKind(ejectionInfo?.kind)}</span>
            </div>
          </div>

          {/* Restart Policy Explanation */}
          <div className="space-y-3 p-5 rounded-2xl bg-slate-950 border border-slate-800 text-xs leading-relaxed">
            <p className="font-bold text-slate-200 text-sm flex items-center gap-2">
              <RotateCcw className="w-4 h-4 text-brand-400" />
              <span>पुन्हा परीक्षा सुरू करण्याचे नियम (Test Restart & Reshuffle Policy):</span>
            </p>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-1">
              <div className="flex items-start gap-2.5 p-3 rounded-xl bg-slate-900/70 border border-slate-800">
                <Shuffle className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5" />
                <div>
                  <strong className="text-slate-100 block">प्रश्नांचा नवीन क्रम (Shuffled)</strong>
                  <span className="text-slate-400 text-[11px]">
                    सर्व प्रश्न व पर्याय नवीन क्रमाने बदलले आहेत. परीक्षा प्रश्न १ पासून सुरू होईल.
                  </span>
                </div>
              </div>

              <div className="flex items-start gap-2.5 p-3 rounded-xl bg-slate-900/70 border border-slate-800">
                <Clock className="w-4 h-4 text-indigo-400 shrink-0 mt-0.5" />
                <div>
                  <strong className="text-slate-100 block">ताजा ६० मिनिटांचा वेळ (Fresh Timer)</strong>
                  <span className="text-slate-400 text-[11px]">
                    परीक्षेचा घड्याळी वेळ नव्याने ६० मिनिटांवर रीसेट झाला आहे.
                  </span>
                </div>
              </div>

              <div className="flex items-start gap-2.5 p-3 rounded-xl bg-slate-900/70 border border-slate-800">
                <CheckCircle2 className="w-4 h-4 text-brand-400 shrink-0 mt-0.5" />
                <div>
                  <strong className="text-slate-100 block">आधीची उत्तरे सुरक्षित (Saved Work)</strong>
                  <span className="text-slate-400 text-[11px]">
                    आधी सेव्ह केलेली उत्तरे सुरक्षित आहेत व संबंधित प्रश्नांवर ती आधीप्रमाणेच दिसतील.
                  </span>
                </div>
              </div>

              <div className="flex items-start gap-2.5 p-3 rounded-xl bg-slate-900/70 border border-slate-800">
                <Shield className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
                <div>
                  <strong className="text-slate-100 block">५ नवीन चेतावण्या (Fresh Warnings)</strong>
                  <span className="text-slate-400 text-[11px]">
                    पुन्हा ५ चेतावण्यांची मर्यादा ओलांडल्यास परीक्षा पुन्हा रीस्टार्ट होईल.
                  </span>
                </div>
              </div>
            </div>
          </div>

          {/* Action Button */}
          <div className="pt-2 space-y-2">
            <button
              onClick={handleStart}
              disabled={!canProceed || loading}
              className={`w-full py-4 px-6 rounded-2xl font-bold text-sm tracking-wide transition-all flex items-center justify-center gap-2 cursor-pointer shadow-lg ${
                canProceed && !loading
                  ? "bg-rose-600 hover:bg-rose-500 text-white shadow-rose-600/30 active:scale-[0.99]"
                  : "bg-slate-800 text-slate-500 border border-slate-700 cursor-not-allowed"
              }`}
            >
              {loading ? (
                <>
                  <div className="w-4 h-4 border-2 border-white border-t-transparent rounded-full animate-spin"></div>
                  <span>नवीन प्रश्नांसह परीक्षा लोड होत आहे...</span>
                </>
              ) : !canProceed ? (
                <>
                  <span>कृपया प्रतीक्षा करा ({countdown}s)...</span>
                </>
              ) : (
                <>
                  <RotateCcw className="w-4 h-4" />
                  <span>समजले, नवीन प्रश्नांसह परीक्षा पुन्हा सुरू करा / Re-Enter Test</span>
                  <ArrowRight className="w-4 h-4" />
                </>
              )}
            </button>
            <p className="text-center text-[11px] text-slate-500">
              बटण दाबल्यानंतर फुलस्क्रीन सुरू होईल व प्रश्न क्रमांक १ पासून परीक्षा सुरू होईल.
            </p>
          </div>
        </div>
      </main>

      {/* Footer */}
      <footer className="h-12 border-t border-slate-900 text-center text-xs text-slate-600 flex items-center justify-center">
        <span>CS Creative Solutions • Automated Proctoring & Shuffled Re-Entry Engine</span>
      </footer>
    </div>
  );
};
