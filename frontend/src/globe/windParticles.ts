import type { LngLat } from "./types.ts";
import { gridBounds, step, windAt, windColor, type WindField } from "./weather.ts";

/** What the particles need from the map, so this file stays renderer-neutral. */
export interface ParticleHost {
  container: HTMLElement;
  /** Screen position of a point, or null when it is on the far side of the globe. */
  project(point: LngLat): { x: number; y: number } | null;
  zoom(): number;
  /** Called whenever the view moves, so trails can be cleared. */
  onMove(listener: () => void): () => void;
}

interface Particle {
  at: LngLat;
  age: number;
  life: number;
}

const FADE = 0.94; // how much of the previous frame's trails survive
const LIFE_MIN = 60;
const LIFE_SPREAD = 90;

/**
 * Windy-style wind particles: dots carried by the interpolated wind, leaving short fading
 * trails, drawn on a 2D canvas over the map. Off by default; fewer particles on weak devices.
 */
export class WindParticles {
  private readonly canvas: HTMLCanvasElement;
  private readonly context: CanvasRenderingContext2D;
  private particles: Particle[] = [];
  private field: WindField | null = null;
  private frame = 0;
  private running = false;
  private readonly stopMove: () => void;
  private readonly resizeObserver: ResizeObserver | null;
  private readonly host: ParticleHost;
  private readonly count: number;
  private readonly random: () => number;

  constructor(host: ParticleHost, count: number, random: () => number = Math.random) {
    this.host = host;
    this.count = count;
    this.random = random;
    this.canvas = document.createElement("canvas");
    this.canvas.className = "wind-particles";
    this.canvas.setAttribute("aria-hidden", "true");
    const context = this.canvas.getContext("2d");
    if (!context) throw new Error("no 2D canvas");
    this.context = context;
    host.container.appendChild(this.canvas);
    this.resize();
    this.stopMove = host.onMove(() => this.clear());
    this.resizeObserver =
      typeof ResizeObserver === "undefined" ? null : new ResizeObserver(() => this.resize());
    this.resizeObserver?.observe(host.container);
  }

  setField(field: WindField | null): void {
    this.field = field;
    this.particles = field ? Array.from({ length: this.count }, () => this.spawn(field)) : [];
    this.clear();
  }

  setRunning(running: boolean): void {
    if (running === this.running) return;
    this.running = running;
    this.canvas.style.display = running ? "block" : "none";
    if (running) this.frame = requestAnimationFrame(this.tick);
    else cancelAnimationFrame(this.frame);
  }

  destroy(): void {
    this.setRunning(false);
    this.stopMove();
    this.resizeObserver?.disconnect();
    this.canvas.remove();
  }

  private spawn(field: WindField): Particle {
    const [[west, south], [east, north]] = gridBounds(field.grid);
    return {
      at: [west + this.random() * (east - west), south + this.random() * (north - south)],
      age: 0,
      life: LIFE_MIN + Math.floor(this.random() * LIFE_SPREAD),
    };
  }

  private resize(): void {
    const ratio = Math.min(window.devicePixelRatio || 1, 2);
    const { clientWidth, clientHeight } = this.host.container;
    this.canvas.width = Math.round(clientWidth * ratio);
    this.canvas.height = Math.round(clientHeight * ratio);
    this.context.setTransform(ratio, 0, 0, ratio, 0, 0);
  }

  private clear(): void {
    this.context.clearRect(0, 0, this.canvas.width, this.canvas.height);
  }

  private readonly tick = (): void => {
    if (!this.running) return;
    const field = this.field;
    const context = this.context;
    // Fade the old trails instead of wiping them: that is what draws the streaks.
    context.save();
    context.setTransform(1, 0, 0, 1, 0, 0);
    context.globalCompositeOperation = "destination-in";
    context.fillStyle = `rgba(0, 0, 0, ${FADE})`;
    context.fillRect(0, 0, this.canvas.width, this.canvas.height);
    context.restore();

    if (field) {
      // Roughly the same speed on screen at every zoom: about 1 px per frame at 10 m/s.
      const scale = 0.001 * 2 ** (5 - this.host.zoom());
      context.lineWidth = 1.6;
      for (let k = 0; k < this.particles.length; k++) {
        const particle = this.particles[k]!;
        const wind = windAt(field, particle.at);
        particle.age += 1;
        if (!wind || particle.age > particle.life) {
          this.particles[k] = this.spawn(field);
          continue;
        }
        const next = step(particle.at, wind, scale);
        const from = this.host.project(particle.at);
        const to = this.host.project(next);
        particle.at = next;
        if (!from || !to) continue;
        context.strokeStyle = windColor(Math.hypot(wind[0], wind[1]));
        context.beginPath();
        context.moveTo(from.x, from.y);
        context.lineTo(to.x, to.y);
        context.stroke();
      }
    }
    this.frame = requestAnimationFrame(this.tick);
  };
}
