import type { CubismModel } from "@framework/model/cubismmodel";

type MoodKind = "neutral" | "shy" | "happy" | "surprised" | "thinking";

const SHY_RE = /(才不是|笨蛋|别误会|哼[！!。，,]|害羞|脸红|讨厌|什么嘛|变态|唔[…\.！!]|别盯着|夸我|喜欢|可爱)/;
const HAPPY_RE = /(哈哈|不错|开心|太好|干得漂亮|真棒|有趣|嘿嘿|表扬|加油|祝贺|早安|晚安|陪你|没问题|好呀|😊|😄|✨)/;
const SURPRISED_RE = /(诶|哎呀|真的吗|竟然|不会吧|哇[！!]|惊讶|没想到|居然|！)/;
const THINKING_RE = /(分析|结论|预测|原理|代码|排查|报错|文件|检查|思考|方案|步骤|建议|查了|根据|目录|工作区)/;

function clamp(v: number, min = -1, max = 1): number {
  return v < min ? min : v > max ? max : v;
}

function approach(current: number, target: number, dt: number, speed: number): number {
  const k = 1 - Math.exp(-speed * dt);
  return current + (target - current) * k;
}

function detectMood(text: string): MoodKind {
  const t = text.trim();
  if (!t) return "neutral";
  if (SHY_RE.test(t)) return "shy";
  if (SURPRISED_RE.test(t)) return "surprised";
  if (HAPPY_RE.test(t)) return "happy";
  if (THINKING_RE.test(t)) return "thinking";
  return "neutral";
}

/**
 * Lightweight procedural micro-expression overlay tailored to Kurisu's real
 * parameters in `kurisu.moc3` (`Amadeus part 2.cdi3.json`):
 *   - ParamEyeBallX / ParamEyeBallY: mouse cursor gaze + idle saccades
 *   - Param / Param2: subtle eyelash wiggle
 *   - Param3: iris scale / breathing pupil micro-dilation
 *   - Param6: arms-crossed thinking pose
 *   - Param8: thinking face expression
 *   - Param9: blushing
 *   - ParamEyeRSmile: smile eyes accent
 *   - ParamMouthForm: smile / subtle pout
 */
export class ExpressiveOverlay {
  private indices = new Map<string, number>();
  private indexReady = false;
  private bound = false;
  private canvas: HTMLCanvasElement | null = null;

  // Pointer gaze
  private pointerX = 0;
  private pointerY = 0;
  private lastPointerMove = 0;
  private gazeX = 0;
  private gazeY = 0;

  // Idle saccade timer
  private clock = 0;
  private nextSaccadeAt = 3.5;
  private saccadeX = 0;
  private saccadeY = 0;

  // Mood state from latest assistant reply
  private mood: MoodKind = "neutral";
  private moodRemaining = 0;
  private lastMsgText = "";
  private nextDomPoll = 0;
  private isBusy = false;

  // Smoothly eased parameter channels
  private blush = 0;
  private mouthForm = 0;
  private eyeSmile = 0;
  private iris = 0;
  private thinkArm = 0;
  private thinkFace = 0;

  private onPointerMove = (e: PointerEvent): void => {
    this.lastPointerMove = this.clock;
    const rect = this.canvas?.getBoundingClientRect();
    if (rect && rect.width > 0 && rect.height > 0) {
      const cx = rect.left + rect.width * 0.5;
      const cy = rect.top + rect.height * 0.3;
      this.pointerX = clamp((e.clientX - cx) / (Math.max(rect.width, 300) * 0.65), -0.92, 0.92);
      this.pointerY = clamp((cy - e.clientY) / (Math.max(rect.height, 400) * 0.55), -0.68, 0.62);
    } else {
      const nx = (e.clientX / Math.max(1, window.innerWidth)) * 2 - 1;
      const ny = 1 - (e.clientY / Math.max(1, window.innerHeight)) * 2;
      this.pointerX = clamp(nx * 0.85, -0.9, 0.9);
      this.pointerY = clamp(ny * 0.55, -0.6, 0.55);
    }
  };

  attach(canvas: HTMLCanvasElement): void {
    this.canvas = canvas;
    if (this.bound) return;
    this.bound = true;
    window.addEventListener("pointermove", this.onPointerMove, { passive: true });
  }

  detach(): void {
    if (this.bound) {
      window.removeEventListener("pointermove", this.onPointerMove);
      this.bound = false;
    }
    this.canvas = null;
    this.reset();
  }

  reset(): void {
    this.indices.clear();
    this.indexReady = false;
    this.mood = "neutral";
    this.moodRemaining = 0;
    this.blush = 0;
    this.mouthForm = 0;
    this.eyeSmile = 0;
    this.iris = 0;
    this.thinkArm = 0;
    this.thinkFace = 0;
  }

  private ensureIndices(model: CubismModel): void {
    if (this.indexReady) return;
    const count = model.getParameterCount();
    for (let i = 0; i < count; i++) {
      this.indices.set(model.getParameterId(i).getString(), i);
    }
    this.indexReady = true;
  }

  private setParam(model: CubismModel, id: string, value: number): void {
    const idx = this.indices.get(id);
    if (idx === undefined) return;
    const min = model.getParameterMinimumValue(idx);
    const max = model.getParameterMaximumValue(idx);
    model.setParameterValueByIndex(idx, clamp(value, min, max));
  }

  private addParam(model: CubismModel, id: string, delta: number): void {
    const idx = this.indices.get(id);
    if (idx === undefined || Math.abs(delta) < 0.0005) return;
    const min = model.getParameterMinimumValue(idx);
    const max = model.getParameterMaximumValue(idx);
    const cur = model.getParameterValueByIndex(idx);
    model.setParameterValueByIndex(idx, clamp(cur + delta, min, max));
  }

  private pollChatDom(): void {
    try {
      // Match App.tsx's real generating/thinking indicator class
      const busyEl = document.querySelector(
        ".message.assistant.reply-indicator, .composer button.stop, .typing-indicator"
      );
      this.isBusy = Boolean(busyEl);

      // Check latest assistant reply bubble (ignore reply-indicator placeholder)
      const bubbles = document.querySelectorAll(
        ".message.assistant:not(.reply-indicator):not(.delivery-problem) .bubble"
      );
      if (bubbles.length > 0) {
        const last = bubbles[bubbles.length - 1];
        const text = (last.textContent || "").trim();
        if (text && text !== this.lastMsgText && text.length >= 2) {
          this.lastMsgText = text;
          const next = detectMood(text);
          if (next !== "neutral") {
            this.mood = next;
            this.moodRemaining = next === "surprised" ? 6.0 : 9.0;
          }
        }
      }
    } catch {
      /* ignore DOM errors */
    }
  }

  apply(model: CubismModel, motionPriority: number, dt: number, isSpeaking: boolean): void {
    this.ensureIndices(model);
    this.clock += dt;

    if (this.clock >= this.nextDomPoll) {
      this.nextDomPoll = this.clock + 0.25;
      this.pollChatDom();
    }
    if (this.moodRemaining > 0) {
      this.moodRemaining = Math.max(0, this.moodRemaining - dt);
      if (this.moodRemaining === 0) this.mood = "neutral";
    }

    // Do not fight explicit touch/reaction animations (pat, poke, tickle, rub)
    if (motionPriority > 1) return;

    // 1. Gaze target: mouse follow when active, gentle idle saccade otherwise
    const pointerIdle = this.clock - this.lastPointerMove > 3.0;
    if (pointerIdle && this.clock >= this.nextSaccadeAt) {
      this.nextSaccadeAt = this.clock + 2.4 + Math.random() * 3.2;
      const roll = Math.random();
      if (roll < 0.35) {
        this.saccadeX = 0;
        this.saccadeY = 0;
      } else {
        this.saccadeX = (Math.random() * 2 - 1) * 0.58;
        this.saccadeY = (Math.random() * 2 - 1) * 0.30;
      }
    }

    let targetGX = pointerIdle ? this.saccadeX : this.pointerX;
    let targetGY = pointerIdle ? this.saccadeY : this.pointerY;

    if (this.isBusy) {
      targetGX = -0.48;
      targetGY = 0.32;
    } else if (this.mood === "shy") {
      targetGX = -0.52;
      targetGY = -0.24;
    }

    this.gazeX = approach(this.gazeX, targetGX, dt, pointerIdle ? 3.8 : 7.5);
    this.gazeY = approach(this.gazeY, targetGY, dt, pointerIdle ? 3.8 : 7.5);
    this.setParam(model, "ParamEyeBallX", this.gazeX);
    this.setParam(model, "ParamEyeBallY", this.gazeY);

    // 2. Mood & thinking targets (stronger, clearly readable)
    const targetBlush = this.mood === "shy" ? 0.88 : 0;
    const targetMouthForm =
      this.mood === "happy" ? 0.82 : this.mood === "shy" ? -0.22 : isSpeaking ? 0.22 : 0;
    const targetEyeSmile = this.mood === "happy" ? 0.42 : 0;
    const targetIris =
      (this.mood === "surprised" ? 0.55 : this.mood === "happy" ? 0.18 : this.mood === "shy" ? -0.15 : 0) +
      Math.sin(this.clock * 1.5) * 0.06;
    const targetThinkArm = this.isBusy ? 0.92 : this.mood === "thinking" ? 0.65 : 0;
    const targetThinkFace = this.isBusy ? 0.90 : this.mood === "thinking" ? 0.60 : 0;

    this.blush = approach(this.blush, targetBlush, dt, 3.2);
    this.mouthForm = approach(this.mouthForm, targetMouthForm, dt, 4.5);
    this.eyeSmile = approach(this.eyeSmile, targetEyeSmile, dt, 4.5);
    this.iris = approach(this.iris, targetIris, dt, 5.5);
    this.thinkArm = approach(this.thinkArm, targetThinkArm, dt, 3.0);
    this.thinkFace = approach(this.thinkFace, targetThinkFace, dt, 3.2);

    if (this.blush > 0.01) this.setParam(model, "Param9", this.blush);
    if (Math.abs(this.mouthForm) > 0.01) this.setParam(model, "ParamMouthForm", this.mouthForm);
    if (this.eyeSmile > 0.01) this.addParam(model, "ParamEyeRSmile", this.eyeSmile);
    this.addParam(model, "Param3", this.iris);
    if (this.thinkArm > 0.01) this.setParam(model, "Param6", this.thinkArm);
    if (this.thinkFace > 0.01) this.setParam(model, "Param8", this.thinkFace);

    // 3. Organic eyelash micro-wiggle (stronger when surprised or speaking)
    const lashAmp = this.mood === "surprised" ? 0.24 : isSpeaking ? 0.10 : 0.04;
    const lashWave = Math.sin(this.clock * (this.mood === "surprised" ? 10.5 : 3.4)) * lashAmp;
    this.addParam(model, "Param", lashWave);
    this.addParam(model, "Param2", lashWave * 0.8);
  }
}
