export interface ProctorCallbacks {
  onWarning: (tier: string, message: string, kind: string, remainingWarnings: number, warningNumber?: number) => void;
  onPostFinalNoted: (kind: string, message: string) => void;
  onRestart?: (message: string, kind: string) => void;
  onCameraOff?: (isOff: boolean) => void;
  onProctorMessage?: (message: string, sender: string) => void;
}

export class ProctorEngine {
  private stream: MediaStream | null = null;
  private callbacks: ProctorCallbacks;
  private isRunning = false;
  private examSessionId?: number;
  private tabSwitchCount = 0;

  private heartbeatInterval: any = null;
  private healthKeepaliveInterval: any = null;
  private localCameraCheckInterval: any = null;
  private ws: WebSocket | null = null;
  private wsReconnectTimeout: any = null;
  private multipleTabsBlocked = false;

  // Debounce & Cooldown trackers
  private lastViolationTime: Record<string, number> = {};
  private windowBlurTimer: any = null;
  private cameraOffSeconds = 0;

  constructor(callbacks: ProctorCallbacks) {
    this.callbacks = callbacks;
  }

  public start(stream?: MediaStream | null, examSessionId?: number) {
    if (this.isRunning) return;
    this.isRunning = true;
    this.stream = stream || null;
    this.examSessionId = examSessionId;

    this.attachEventListeners();
    this.startLocalCameraTrackCheck();
    this.startHeartbeat();
    this.startHealthKeepalive();
    this.connectSignaling();
  }

  public stop() {
    this.isRunning = false;
    this.detachEventListeners();
    if (this.heartbeatInterval) clearInterval(this.heartbeatInterval);
    if (this.healthKeepaliveInterval) clearInterval(this.healthKeepaliveInterval);
    if (this.localCameraCheckInterval) clearInterval(this.localCameraCheckInterval);
    if (this.windowBlurTimer) clearTimeout(this.windowBlurTimer);
    if (this.wsReconnectTimeout) clearTimeout(this.wsReconnectTimeout);

    if (this.ws) {
      this.ws.close();
      this.ws = null;
    }
  }

  private isLocalCameraLive(): boolean {
    if (!this.stream) return true;
    const vTrack = this.stream.getVideoTracks()[0];
    return !!(vTrack && vTrack.readyState === "live" && !vTrack.muted && vTrack.enabled);
  }

  private startLocalCameraTrackCheck() {
    if (!this.stream) return;
    this.localCameraCheckInterval = setInterval(() => {
      if (!this.isRunning) return;
      const isLive = this.isLocalCameraLive();
      if (!isLive) {
        this.callbacks.onCameraOff?.(true);
        this.cameraOffSeconds++;
        if (this.cameraOffSeconds >= 3) {
          this.cameraOffSeconds = 0;
          this.reportViolation("CAMERA_OFF", { description: "Local camera track stopped, muted, or disabled" });
        }
      } else {
        this.cameraOffSeconds = 0;
        this.callbacks.onCameraOff?.(false);
      }
    }, 1000);
  }

  private connectSignaling() {
    if (!this.isRunning || this.multipleTabsBlocked) return;
    const token = localStorage.getItem("assess_token");
    if (!token) return;

    const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    const wsUrl = `${protocol}//${window.location.host}/ws/signaling?token=${token}`;

    try {
      this.ws = new WebSocket(wsUrl);

      this.ws.onmessage = async (event) => {
        try {
          const msg = JSON.parse(event.data);
          if (msg.type === "error" && msg.code === "MULTIPLE_TABS_BLOCKED") {
            this.multipleTabsBlocked = true;
            return;
          }
          if (msg.type === "proctor_message" && this.callbacks.onProctorMessage) {
            this.callbacks.onProctorMessage(msg.message, msg.sender || "Proctor");
          }
        } catch {}
      };

      this.ws.onclose = () => {
        if (this.isRunning && !this.multipleTabsBlocked) {
          if (this.wsReconnectTimeout) clearTimeout(this.wsReconnectTimeout);
          this.wsReconnectTimeout = setTimeout(() => {
            this.connectSignaling();
          }, 5000 + Math.random() * 3000);
        }
      };

      this.ws.onerror = () => {
        try {
          this.ws?.close();
        } catch {}
      };
    } catch {}
  }

  private attachEventListeners() {
    document.addEventListener("visibilitychange", this.handleVisibilityChange);
    window.addEventListener("blur", this.handleWindowBlur);
    window.addEventListener("focus", this.handleWindowFocus);
    document.addEventListener("fullscreenchange", this.handleFullscreenChange);
    document.addEventListener("copy", this.handleCopyPaste);
    document.addEventListener("cut", this.handleCopyPaste);
    document.addEventListener("paste", this.handleCopyPaste);
    document.addEventListener("contextmenu", this.handleContextMenu);
    window.addEventListener("keydown", this.handleKeyCombos, true);

    if (this.stream) {
      const vTrack = this.stream.getVideoTracks()[0];
      if (vTrack) {
        vTrack.onended = () => this.handleCameraTrackEnded();
        vTrack.onmute = () => this.handleCameraTrackEnded();
        vTrack.onunmute = () => this.callbacks.onCameraOff?.(false);
      }
    }
  }

  private detachEventListeners() {
    document.removeEventListener("visibilitychange", this.handleVisibilityChange);
    window.removeEventListener("blur", this.handleWindowBlur);
    window.removeEventListener("focus", this.handleWindowFocus);
    document.removeEventListener("fullscreenchange", this.handleFullscreenChange);
    document.removeEventListener("copy", this.handleCopyPaste);
    document.removeEventListener("cut", this.handleCopyPaste);
    document.removeEventListener("paste", this.handleCopyPaste);
    document.removeEventListener("contextmenu", this.handleContextMenu);
    window.removeEventListener("keydown", this.handleKeyCombos, true);
  }

  public resetViolationCooldown(kind?: string) {
    if (kind) {
      delete this.lastViolationTime[kind];
    } else {
      this.lastViolationTime = {};
    }
  }

  // --- Send Violation Report (Metadata ONLY, zero image/snapshot payloads) ---
  private async reportViolation(kind: string, detail: Record<string, any> = {}) {
    if (!this.isRunning) return;

    const now = Date.now();
    const lastTime = this.lastViolationTime[kind] || 0;
    if (now - lastTime < 2500) return;
    this.lastViolationTime[kind] = now;

    if (kind === "TAB_SWITCH") {
      this.tabSwitchCount += 1;
    }

    try {
      const res = await fetch("/api/candidate/violation", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${localStorage.getItem("assess_token") || ""}`,
        },
        body: JSON.stringify({
          kind,
          detail,
        }),
      });

      if (!res.ok) return;
      const data = await res.json();

      if (data.action === "RESTART" || data.warning_tier === "RESTART") {
        if (this.callbacks.onRestart) {
          this.callbacks.onRestart(data.message || "Test restarted due to exceeding 5 warnings.", kind);
        } else {
          this.callbacks.onWarning("RESTART", data.message, kind, 0, 6);
        }
        return;
      }

      if (["WARNING_1", "WARNING_2", "WARNING_3", "WARNING_4", "FINAL_WARNING", "POST_FINAL_NOTED"].includes(data.warning_tier)) {
        const warnNum = data.warning_count || 1;
        const remaining = Math.max(0, 5 - warnNum);
        this.callbacks.onWarning(data.warning_tier, data.message, kind, remaining, warnNum);
      }
    } catch {}
  }

  private handleCameraTrackEnded = () => {
    this.callbacks.onCameraOff?.(true);
    this.reportViolation("CAMERA_OFF", { description: "Local camera track interrupted or revoked" });
  };

  private handleVisibilityChange = () => {
    if (document.hidden) {
      this.reportViolation("TAB_SWITCH", { description: "Candidate switched away from browser tab" });
    }
  };

  private handleWindowBlur = () => {
    if (this.windowBlurTimer) clearTimeout(this.windowBlurTimer);
    this.windowBlurTimer = setTimeout(() => {
      this.reportViolation("TAB_SWITCH", { description: "Candidate unfocused or switched window" });
    }, 600);
  };

  private handleWindowFocus = () => {
    if (this.windowBlurTimer) {
      clearTimeout(this.windowBlurTimer);
      this.windowBlurTimer = null;
    }
  };

  private handleFullscreenChange = () => {
    if (!document.fullscreenElement) {
      this.reportViolation("FULLSCREEN_EXIT", { description: "Candidate exited compulsory fullscreen mode" });
    }
  };

  private handleCopyPaste = (e: ClipboardEvent) => {
    e.preventDefault();
    this.reportViolation("COPY_PASTE", { action: e.type, description: "Prohibited clipboard action attempted" });
  };

  private handleContextMenu = (e: MouseEvent) => {
    e.preventDefault();
  };

  private handleKeyCombos = (e: KeyboardEvent) => {
    const key = e.key.toUpperCase();
    const isCtrl = e.ctrlKey || e.metaKey;

    if (
      key === "F12" ||
      (isCtrl && ["I", "J", "C", "U", "S", "P"].includes(key)) ||
      (isCtrl && e.shiftKey && ["I", "J", "C"].includes(key))
    ) {
      e.preventDefault();
      e.stopPropagation();
      this.reportViolation("DEV_TOOLS_KEY", { keyCombo: `${isCtrl ? "Ctrl+" : ""}${key}` });
    }
  };

  // --- Lightweight Heartbeat Loop (once every 60s with metadata only, zero images) ---
  private startHeartbeat() {
    const intervalMs = 60000 + Math.floor(Math.random() * 4000);
    this.heartbeatInterval = setInterval(async () => {
      if (!this.isRunning) return;
      try {
        const fullscreenActive = !!document.fullscreenElement;
        const cameraActive = this.isLocalCameraLive();
        await fetch("/api/proctor/heartbeat", {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Authorization: `Bearer ${localStorage.getItem("assess_token") || ""}`,
          },
          body: JSON.stringify({
            examSessionId: this.examSessionId,
            cameraActive,
            tabSwitchCount: this.tabSwitchCount,
            timestamp: Date.now() / 1000,
            fullscreen_active: fullscreenActive,
            camera_active: cameraActive,
          }),
        });
      } catch {}
    }, intervalMs);
  }

  // --- Render Free-Tier Keepalive Ping (GET /api/health every 10 minutes, zero DB hit) ---
  private startHealthKeepalive() {
    this.healthKeepaliveInterval = setInterval(async () => {
      if (!this.isRunning) return;
      try {
        await fetch("/api/health");
      } catch {}
    }, 10 * 60 * 1000);
  }
}
