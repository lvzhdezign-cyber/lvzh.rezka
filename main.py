import os
import sys
import json
import glob
import math
import random
import shutil
import threading
import subprocess
import tkinter as tk
from tkinter import filedialog, messagebox
import numpy as np

try:
    import webview
    HAS_WEBVIEW = True
except Exception:
    HAS_WEBVIEW = False


def get_ffmpeg_paths():
    base_dir = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    candidates_ff = [
        os.path.join(base_dir, "ffmpeg.exe"),
        os.path.join(base_dir, "_internal", "ffmpeg.exe"),
        shutil.which("ffmpeg"),
    ]
    candidates_fp = [
        os.path.join(base_dir, "ffprobe.exe"),
        os.path.join(base_dir, "_internal", "ffprobe.exe"),
        shutil.which("ffprobe"),
    ]
    ff = next((p for p in candidates_ff if p and os.path.exists(p)), None)
    fp = next((p for p in candidates_fp if p and os.path.exists(p)), None)
    return ff, fp


def get_duration(video_path, ffprobe_bin):
    cmd = [
        ffprobe_bin, "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        video_path
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    try:
        return float(res.stdout.strip())
    except ValueError:
        return 0.0


def find_moments_energy(video_path, ffmpeg_bin, ffprobe_bin, clip_len=30, top_n=5):
    total_dur = get_duration(video_path, ffprobe_bin)
    if total_dur <= clip_len:
        return [0.0]

    cmd = [
        ffmpeg_bin, "-i", video_path,
        "-vn", "-ac", "1", "-ar", "8000",
        "-f", "s16le", "-"
    ]
    proc = subprocess.run(cmd, capture_output=True)
    audio = np.frombuffer(proc.stdout, dtype=np.int16).astype(np.float32)

    sr = 8000
    total_secs = int(len(audio) // sr)
    if total_secs <= clip_len:
        return [0.0]

    sec_energy = np.array([
        np.mean(np.abs(audio[i * sr:(i + 1) * sr]))
        for i in range(total_secs)
    ])

    scores = []
    for start in range(0, total_secs - clip_len):
        scores.append((float(np.mean(sec_energy[start:start + clip_len])), start))
    scores.sort(reverse=True, key=lambda x: x[0])

    picked = []
    for _, st in scores:
        if all(abs(st - p) >= clip_len for p in picked):
            picked.append(float(st))
        if len(picked) >= top_n:
            break
    picked.sort()
    return picked if picked else [0.0]


HTML_UI = r"""<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="UTF-8">
<title>STUDIO // Vertical Clips</title>
<style>
  :root {
    --bg: #07090e;
    --card: #111520;
    --card-2: #171c2b;
    --line: rgba(255,255,255,0.08);
    --text: #f5f7fb;
    --muted: #8c96ab;
    --accent: #7c5cff;
    --accent-2: #22d3ee;
    --ok: #22c55e;
  }
  * { box-sizing: border-box; user-select: none; }
  body {
    margin: 0;
    background: var(--bg);
    color: var(--text);
    font-family: 'Segoe UI', Inter, Arial, sans-serif;
    min-height: 100vh;
    overflow-x: hidden;
    position: relative;
  }
  /* Живые блики / свечение на фоне */
  .glow-1 {
    position: fixed; top: -180px; left: -120px; width: 520px; height: 520px;
    background: radial-gradient(circle, rgba(124,92,255,0.28), transparent 70%);
    filter: blur(24px); pointer-events: none; z-index: 0;
    animation: floatGlow 9s ease-in-out infinite alternate;
  }
  .glow-2 {
    position: fixed; bottom: -200px; right: -120px; width: 560px; height: 560px;
    background: radial-gradient(circle, rgba(34,211,238,0.18), transparent 70%);
    filter: blur(28px); pointer-events: none; z-index: 0;
    animation: floatGlow 11s ease-in-out infinite alternate-reverse;
  }
  @keyframes floatGlow {
    0% { transform: translate(0, 0) scale(1); }
    100% { transform: translate(35px, -25px) scale(1.08); }
  }

  .wrap {
    position: relative; z-index: 1;
    max-width: 1280px; margin: 0 auto; padding: 20px 24px 96px;
  }
  .topbar {
    display: flex; align-items: center; justify-content: space-between;
    margin-bottom: 18px;
  }
  .brand {
    display: flex; align-items: center; gap: 12px;
    font-size: 22px; font-weight: 800; letter-spacing: 0.3px;
  }
  .logo-badge {
    width: 36px; height: 36px; border-radius: 11px;
    background: linear-gradient(135deg, var(--accent), var(--accent-2));
    display: grid; place-items: center; font-weight: 900; color: #07090e;
    box-shadow: 0 0 24px rgba(124,92,255,0.45);
  }
  .pill {
    background: rgba(255,255,255,0.06); border: 1px solid var(--line);
    padding: 7px 14px; border-radius: 999px; font-size: 12px; color: var(--muted);
  }

  .grid {
    display: grid; grid-template-columns: 1.45fr 1fr; gap: 18px;
  }
  @media (max-width: 960px) { .grid { grid-template-columns: 1fr; } }

  .card {
    background: linear-gradient(180deg, rgba(255,255,255,0.04), rgba(255,255,255,0.015));
    backdrop-filter: blur(14px);
    border: 1px solid var(--line);
    border-radius: 20px;
    padding: 18px;
    margin-bottom: 16px;
    box-shadow: 0 14px 36px rgba(0,0,0,0.45);
    transition: border-color 0.25s, transform 0.25s;
  }
  .card:hover { border-color: rgba(124,92,255,0.35); }
  .card-title { font-size: 16px; font-weight: 700; margin: 0 0 6px; }
  .card-sub { font-size: 13px; color: var(--muted); margin: 0 0 14px; line-height: 1.45; }

  .seg-row { display: flex; gap: 8px; margin-bottom: 12px; }
  .seg-btn {
    flex: 1; padding: 10px 12px; border-radius: 12px; border: 1px solid var(--line);
    background: var(--card-2); color: var(--muted); font-weight: 600; font-size: 13px;
    cursor: pointer; transition: all 0.2s;
  }
  .seg-btn.active {
    background: linear-gradient(135deg, rgba(124,92,255,0.28), rgba(34,211,238,0.14));
    border-color: rgba(124,92,255,0.65); color: #fff;
    box-shadow: 0 0 20px rgba(124,92,255,0.25);
  }

  .input-line { display: flex; gap: 8px; margin-bottom: 10px; }
  input[type="text"], select, input[type="number"] {
    width: 100%; background: #0a0d14; border: 1px solid var(--line);
    color: var(--text); border-radius: 12px; padding: 10px 12px; font-size: 13px;
    outline: none; transition: border-color 0.2s;
  }
  input:focus, select:focus { border-color: var(--accent); }

  .btn {
    background: var(--card-2); border: 1px solid var(--line); color: var(--text);
    padding: 10px 14px; border-radius: 12px; font-size: 13px; font-weight: 600;
    cursor: pointer; white-space: nowrap; transition: all 0.2s;
  }
  .btn:hover { background: #22293e; border-color: rgba(255,255,255,0.2); }
  .btn-primary {
    width: 100%; padding: 14px 18px; border: none; border-radius: 14px;
    background: linear-gradient(135deg, var(--accent), #5b3df5 55%, var(--accent-2));
    color: #fff; font-size: 15px; font-weight: 800; letter-spacing: 0.4px;
    cursor: pointer; box-shadow: 0 8px 28px rgba(124,92,255,0.45);
    transition: transform 0.15s, filter 0.2s;
  }
  .btn-primary:hover { filter: brightness(1.08); transform: translateY(-1px); }
  .btn-primary:active { transform: translateY(1px); }

  .chips { display: flex; flex-wrap: wrap; gap: 7px; margin-bottom: 12px; }
  .chip {
    padding: 6px 12px; border-radius: 999px; font-size: 12px; font-weight: 600;
    background: var(--card-2); border: 1px solid var(--line); color: var(--muted);
    cursor: pointer; transition: 0.2s;
  }
  .chip.active { background: var(--accent); color: #fff; border-color: transparent; }

  .bg-grid {
    display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; margin-bottom: 12px;
  }
  .bg-tile {
    height: 76px; border-radius: 14px; border: 1px solid var(--line);
    padding: 10px; display: flex; flex-direction: column; justify-content: flex-end;
    cursor: pointer; position: relative; overflow: hidden; transition: 0.2s;
    background: linear-gradient(135deg, #1b2236, #101420);
  }
  .bg-tile.selected { border-color: var(--accent-2); box-shadow: 0 0 18px rgba(34,211,238,0.25); }
  .bg-tile span { font-size: 12px; font-weight: 700; position: relative; z-index: 1; }
  .bg-tile small { font-size: 10px; color: var(--muted); position: relative; z-index: 1; }

  .row-3 { display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; margin-bottom: 10px; }
  .row-2 { display: grid; grid-template-columns: repeat(2, 1fr); gap: 10px; margin-bottom: 10px; }
  label.lbl { display: block; font-size: 11px; color: var(--muted); margin-bottom: 5px; font-weight: 600; }

  /* Превью 9:16 как на видео */
  .preview-box {
    width: 240px; height: 426px; margin: 0 auto 14px; border-radius: 22px;
    border: 2px solid rgba(255,255,255,0.14); overflow: hidden;
    display: flex; flex-direction: column; position: relative;
    background: #05070c; box-shadow: 0 18px 44px rgba(0,0,0,0.65);
  }
  .pv-top {
    background: linear-gradient(180deg, #1b2438, #111622);
    display: flex; align-items: center; justify-content: center; text-align: center;
    padding: 10px; font-size: 12px; font-weight: 700; color: #dbeafe;
    transition: height 0.25s ease;
  }
  .pv-bot {
    flex: 1;
    background: linear-gradient(180deg, #0d1320, #16102b);
    display: flex; align-items: center; justify-content: center; text-align: center;
    padding: 10px; font-size: 12px; font-weight: 700; color: #a5f3fc;
  }
  .pv-banner {
    position: absolute; left: 50%; transform: translateX(-50%);
    background: linear-gradient(90deg, var(--accent), var(--accent-2));
    color: #07090e; font-weight: 900; font-size: 11px;
    padding: 5px 14px; border-radius: 999px;
    box-shadow: 0 6px 20px rgba(0,0,0,0.55);
    transition: all 0.25s ease;
  }

  /* Этапы обработки */
  .pct-big { font-size: 32px; font-weight: 900; margin: 0; }
  .pct-sub { font-size: 12px; color: var(--muted); margin: 2px 0 12px; }
  .step-item {
    display: flex; align-items: center; justify-content: space-between;
    padding: 9px 12px; border-radius: 12px; background: rgba(255,255,255,0.025);
    border: 1px solid var(--line); margin-bottom: 7px; font-size: 13px;
  }
  .step-dot { width: 10px; height: 10px; border-radius: 50%; background: #334155; }
  .step-item.done .step-dot { background: var(--ok); box-shadow: 0 0 10px var(--ok); }
  .step-item.active .step-dot { background: var(--accent-2); box-shadow: 0 0 12px var(--accent-2); }

  .log {
    background: #070a10; border: 1px solid var(--line); border-radius: 12px;
    padding: 10px; height: 125px; overflow-y: auto;
    font-family: Consolas, monospace; font-size: 11px; color: #cbd5e1;
  }

  /* Нижний таб-бар */
  .dock {
    position: fixed; bottom: 14px; left: 50%; transform: translateX(-50%);
    background: rgba(15, 19, 30, 0.88); backdrop-filter: blur(18px);
    border: 1px solid rgba(255,255,255,0.12); border-radius: 20px;
    padding: 6px 10px; display: flex; gap: 6px; z-index: 20;
    box-shadow: 0 16px 40px rgba(0,0,0,0.65);
  }
  .dock-btn {
    background: transparent; border: none; color: var(--muted);
    padding: 8px 16px; border-radius: 14px; font-size: 12px; font-weight: 700;
    cursor: pointer; transition: 0.2s;
  }
  .dock-btn.active { background: rgba(124,92,255,0.22); color: #fff; }
</style>
</head>
<body>
  <div class="glow-1"></div>
  <div class="glow-2"></div>

  <div class="wrap">
    <div class="topbar">
      <div class="brand">
        <div class="logo-badge">V</div>
        <span>STUDIO <span style="color:var(--muted);font-weight:500;font-size:14px;">// 9:16 Auto Clipper</span></span>
      </div>
      <div class="pill" id="statusPill">Готово к запуску</div>
    </div>

    <div class="grid">
      <div>
        <div class="card">
          <div class="card-title">Новый эфир / ролик</div>
          <div class="card-sub">Ссылка на YouTube/видео или файл с ПК — нарежем на вертикальные ролики с фоном и баннером.</div>

          <div class="seg-row">
            <button class="seg-btn active" id="modeLink" onclick="setSrcMode('link')">Ссылка</button>
            <button class="seg-btn" id="modeFile" onclick="setSrcMode('file')">Файл с ПК</button>
          </div>

          <div class="input-line">
            <input type="text" id="videoSrc" placeholder="Вставь ссылку на видео или путь к .mp4...">
            <button class="btn" onclick="pickFile('video')">Выбрать</button>
          </div>

          <div class="input-line">
            <input type="text" id="bgFolder" placeholder="Папка с нижними фоновыми видео (.mp4)...">
            <button class="btn" onclick="pickFolder('bg')">Фоны</button>
          </div>

          <div class="input-line">
            <input type="text" id="bannerPath" placeholder="Баннер (.png) — логотип, плашка или промо...">
            <button class="btn" onclick="pickFile('banner')">Баннер</button>
          </div>

          <div class="input-line">
            <input type="text" id="outFolder" placeholder="Папка сохранения готовых роликов...">
            <button class="btn" onclick="pickFolder('out')">Куда</button>
          </div>
        </div>

        <div class="card">
          <div class="card-title">Фон снизу и пропорции кадра</div>
          <div class="card-sub">Выбери категорию и долю экрана нижнего фона.</div>

          <div class="chips" id="catChips">
            <div class="chip active" onclick="pickCat(this, 'Все')">Все</div>
            <div class="chip" onclick="pickCat(this, 'Залипательное')">Залипательное</div>
            <div class="chip" onclick="pickCat(this, 'GTA')">GTA</div>
            <div class="chip" onclick="pickCat(this, 'Minecraft')">Minecraft</div>
            <div class="chip" onclick="pickCat(this, 'Subway')">Subway</div>
          </div>

          <div class="bg-grid">
            <div class="bg-tile selected" onclick="selectTile(this, 'Спирали и неон')">
              <span>Спирали и неон</span><small>Залипательное</small>
            </div>
            <div class="bg-tile" onclick="selectTile(this, 'Ночной дрифт / GTA')">
              <span>Ночной дрифт</span><small>GTA</small>
            </div>
            <div class="bg-tile" onclick="selectTile(this, 'Паркур / Minecraft')">
              <span>Паркур</span><small>Minecraft</small>
            </div>
          </div>

          <div class="row-3">
            <div>
              <label class="lbl">Доля фона снизу</label>
              <select id="bgShare" onchange="updatePreview()">
                <option value="0.5" selected>50% (половина)</option>
                <option value="0.6">60%</option>
                <option value="0.7">70%</option>
              </select>
            </div>
            <div>
              <label class="lbl">Позиция баннера</label>
              <select id="bannerPos" onchange="updatePreview()">
                <option value="center" selected>На стыке</option>
                <option value="top">Сверху</option>
                <option value="bottom">Снизу</option>
              </select>
            </div>
            <div>
              <label class="lbl">Размер баннера (%)</label>
              <input type="number" id="bannerScale" value="65" min="25" max="95" onchange="updatePreview()">
            </div>
          </div>

          <div class="row-3">
            <div>
              <label class="lbl">Длина ролика (сек)</label>
              <input type="number" id="clipLen" value="30" min="10" max="120">
            </div>
            <div>
              <label class="lbl">Кол-во роликов</label>
              <input type="number" id="clipCount" value="5" min="1" max="20">
            </div>
            <div>
              <label class="lbl">Качество видео</label>
              <select id="quality">
                <option value="1080_high" selected>1080p Высокое</option>
                <option value="1080_fast">1080p Быстрое</option>
                <option value="720_fast">720p Лёгкое</option>
              </select>
            </div>
          </div>

          <div class="row-2">
            <div>
              <label class="lbl">Поиск моментов</label>
              <select id="momentMode">
                <option value="loud" selected>По громкости / пикам</option>
                <option value="even">Равномерно по видео</option>
              </select>
            </div>
            <div>
              <label class="lbl">Звук фона</label>
              <select id="muteBg">
                <option value="1" selected>Заглушить фон</option>
                <option value="0">Оставить тихо</option>
              </select>
            </div>
          </div>

          <button class="btn-primary" id="startBtn" onclick="runBuild()">▶ НАРЕЗАТЬ РОЛИКИ</button>
        </div>
      </div>

      <div>
        <div class="card">
          <div class="card-title">Превью 9:16 и ход сборки</div>
          <div class="card-sub" id="previewCaption">Верх — исходник • Низ — фон 50% • Баннер на стыке</div>

          <div class="preview-box">
            <div class="pv-top" id="pvTop" style="height:50%;">ВИДЕО СВЕРХУ</div>
            <div class="pv-bot" id="pvBot">ФОН СНИЗУ</div>
            <div class="pv-banner" id="pvBanner" style="top:46%;">БАННЕР</div>
          </div>

          <div class="pct-big" id="pctText">0%</div>
          <div class="pct-sub" id="pctSub">Ожидание запуска</div>

          <div class="step-item" id="st_dl"><span>Скачивание / источник</span><div class="step-dot"></div></div>
          <div class="step-item" id="st_snd"><span>Анализ звука</span><div class="step-dot"></div></div>
          <div class="step-item" id="st_find"><span>Поиск моментов</span><div class="step-dot"></div></div>
          <div class="step-item" id="st_cut"><span>Нарезка и сборка 9:16</span><div class="step-dot"></div></div>
        </div>

        <div class="card">
          <div class="card-title">Лог</div>
          <div class="log" id="logBox"></div>
        </div>
      </div>
    </div>
  </div>

  <div class="dock">
    <button class="dock-btn active" onclick="setTab(this)">Эфиры</button>
    <button class="dock-btn" onclick="setTab(this)">Готовые</button>
    <button class="dock-btn" onclick="setTab(this)">Баннеры</button>
    <button class="dock-btn" onclick="setTab(this)">Настройки</button>
  </div>

<script>
  let selectedBgName = "Спирали и неон";

  function appendLog(msg) {
    const box = document.getElementById("logBox");
    box.innerHTML += msg + "<br>";
    box.scrollTop = box.scrollHeight;
  }

  function setSrcMode(m) {
    document.getElementById("modeLink").classList.toggle("active", m === "link");
    document.getElementById("modeFile").classList.toggle("active", m === "file");
    const inp = document.getElementById("videoSrc");
    inp.placeholder = m === "link" ? "Вставь ссылку на YouTube или прямой URL..." : "Путь к локальному видеофайлу...";
  }

  function pickCat(el, cat) {
    document.querySelectorAll("#catChips .chip").forEach(c => c.classList.remove("active"));
    el.classList.add("active");
    appendLog("Категория фонов: " + cat);
  }

  function selectTile(el, name) {
    document.querySelectorAll(".bg-tile").forEach(t => t.classList.remove("selected"));
    el.classList.add("selected");
    selectedBgName = name;
    updatePreview();
  }

  function setTab(el) {
    document.querySelectorAll(".dock-btn").forEach(b => b.classList.remove("active"));
    el.classList.add("active");
  }

  function updatePreview() {
    const share = parseFloat(document.getElementById("bgShare").value || "0.5");
    const topPct = Math.round((1 - share) * 100);
    const pos = document.getElementById("bannerPos").value;
    const scale = parseInt(document.getElementById("bannerScale").value || "65", 10);

    document.getElementById("pvTop").style.height = topPct + "%";
    const bnr = document.getElementById("pvBanner");
    bnr.style.width = Math.min(92, Math.max(30, scale)) + "%";
    bnr.style.textAlign = "center";

    if (pos === "top") { bnr.style.top = "14px"; }
    else if (pos === "bottom") { bnr.style.top = "378px"; }
    else { bnr.style.top = (topPct * 4.26 - 14) + "px"; }

    document.getElementById("previewCaption").innerText =
      `Верх ${topPct}% • Низ ${Math.round(share*100)}% (${selectedBgName}) • Баннер: ${pos}`;
  }

  function setStep(id, state) {
    const el = document.getElementById(id);
    el.classList.remove("done", "active");
    if (state) el.classList.add(state);
  }

  function setProgress(pct, sub) {
    document.getElementById("pctText").innerText = pct + "%";
    if (sub) document.getElementById("pctSub").innerText = sub;
  }

  async function pickFile(kind) {
    if (window.pywebview && window.pywebview.api) {
      const res = await window.pywebview.api.pick_file(kind);
      if (!res) return;
      if (kind === "video") document.getElementById("videoSrc").value = res;
      if (kind === "banner") document.getElementById("bannerPath").value = res;
    }
  }

  async function pickFolder(kind) {
    if (window.pywebview && window.pywebview.api) {
      const res = await window.pywebview.api.pick_folder(kind);
      if (!res) return;
      if (kind === "bg") document.getElementById("bgFolder").value = res;
      if (kind === "out") document.getElementById("outFolder").value = res;
    }
  }

  async function runBuild() {
    const payload = {
      videoSrc: document.getElementById("videoSrc").value.trim(),
      bgFolder: document.getElementById("bgFolder").value.trim(),
      bannerPath: document.getElementById("bannerPath").value.trim(),
      outFolder: document.getElementById("outFolder").value.trim(),
      bgShare: parseFloat(document.getElementById("bgShare").value || "0.5"),
      bannerPos: document.getElementById("bannerPos").value,
      bannerScale: parseInt(document.getElementById("bannerScale").value || "65", 10),
      clipLen: parseInt(document.getElementById("clipLen").value || "30", 10),
      clipCount: parseInt(document.getElementById("clipCount").value || "5", 10),
      quality: document.getElementById("quality").value,
      momentMode: document.getElementById("momentMode").value,
      muteBg: document.getElementById("muteBg").value === "1"
    };
    if (window.pywebview && window.pywebview.api) {
      await window.pywebview.api.start_cut(payload);
    } else {
      appendLog("Запуск в режиме предпросмотра (без Python API).");
    }
  }

  window.addEventListener("DOMContentLoaded", () => {
    updatePreview();
    if (window.pywebview && window.pywebview.api) {
      window.pywebview.api.get_defaults().then(d => {
        if (d.outFolder) document.getElementById("outFolder").value = d.outFolder;
      });
    }
  });
</script>
</body>
</html>
"""


class BridgeAPI:
    def __init__(self, tk_root):
        self._tk_root = tk_root
        self.window = None
        self.default_out = os.path.join(os.path.expanduser("~"), "Desktop", "VerticalClips_Studio")

    def _js(self, code):
        if self.window:
            try:
                self.window.evaluate_js(code)
            except Exception:
                pass

    def _log(self, text):
        safe = json.dumps(str(text))
        self._js(f"appendLog({safe})")

    def get_defaults(self):
        return {"outFolder": self.default_out}

    def pick_file(self, kind):
        if kind == "banner":
            p = filedialog.askopenfilename(parent=self._tk_root, filetypes=[("Images", "*.png *.jpg *.jpeg *.webp")])
        else:
            p = filedialog.askopenfilename(parent=self._tk_root, filetypes=[("Video", "*.mp4 *.mov *.mkv *.avi *.webm")])
        return p or ""

    def pick_folder(self, kind):
        p = filedialog.askdirectory(parent=self._tk_root)
        return p or ""

    def start_cut(self, cfg):
        threading.Thread(target=self._worker, args=(cfg,), daemon=True).start()

    def _resolve_input(self, src):
        if not src:
            return None
        if os.path.exists(src):
            return src
        if src.startswith("http://") or src.startswith("https://"):
            ytdlp = shutil.which("yt-dlp")
            if ytdlp:
                self._log("Получаю поток через yt-dlp...")
                res = subprocess.run([ytdlp, "-g", "-f", "best[ext=mp4]/best", src], capture_output=True, text=True, timeout=30)
                if res.returncode == 0 and res.stdout.strip():
                    return res.stdout.strip().splitlines()[0]
        return src

    def _worker(self, cfg):
        try:
            self._js("document.getElementById('statusPill').innerText = 'В работе';")
            self._js("setStep('st_dl', 'active'); setProgress(10, 'Подготовка источника...');")

            src = cfg.get("videoSrc", "")
            bg_dir = cfg.get("bgFolder", "")
            out_dir = cfg.get("outFolder", "") or self.default_out
            banner = cfg.get("bannerPath", "")

            if not src:
                self._log("[Ошибка] Укажи ссылку или путь к видео.")
                return
            if not bg_dir or not os.path.isdir(bg_dir):
                self._log("[Ошибка] Выбери папку с нижними фоновыми видео.")
                return

            bgs = (
                glob.glob(os.path.join(bg_dir, "*.mp4"))
                + glob.glob(os.path.join(bg_dir, "*.mov"))
                + glob.glob(os.path.join(bg_dir, "*.mkv"))
            )
            if not bgs:
                self._log("[Ошибка] В папке фонов нет видеофайлов.")
                return

            ff, fp = get_ffmpeg_paths()
            if not ff or not fp:
                self._log("[Ошибка] Не найден ffmpeg.exe / ffprobe.exe.")
                return

            media_ref = self._resolve_input(src)
            self._js("setStep('st_dl', 'done'); setStep('st_snd', 'active'); setProgress(25, 'Анализ звука...');")

            clip_len = max(5, int(cfg.get("clipLen", 30)))
            clip_count = max(1, int(cfg.get("clipCount", 5)))
            self._js("setStep('st_snd', 'done'); setStep('st_find', 'active'); setProgress(40, 'Поиск моментов...');")

            if cfg.get("momentMode") == "even":
                dur = get_duration(media_ref, fp)
                if dur <= clip_len or clip_count <= 1:
                    moments = [0.0]
                else:
                    step = (dur - clip_len) / (clip_count - 1)
                    moments = [round(i * step, 2) for i in range(clip_count)]
            else:
                moments = find_moments_energy(media_ref, ff, fp, clip_len=clip_len, top_n=clip_count)

            self._js("setStep('st_find', 'done'); setStep('st_cut', 'active');")
            self._log(f"Найдено моментов: {len(moments)} -> {[int(m) for m in moments]}")

            os.makedirs(out_dir, exist_ok=True)
            q = cfg.get("quality", "1080_high")
            if q == "720_fast":
                out_w, out_h, crf, preset = 720, 1280, "24", "veryfast"
            elif q == "1080_fast":
                out_w, out_h, crf, preset = 1080, 1920, "22", "veryfast"
            else:
                out_w, out_h, crf, preset = 1080, 1920, "19", "fast"

            share = max(0.25, min(0.75, float(cfg.get("bgShare", 0.5))))
            bot_h = int(out_h * share)
            bot_h -= bot_h % 2
            top_h = out_h - bot_h

            total = len(moments)
            for idx, start_sec in enumerate(moments, 1):
                bg = random.choice(bgs)
                bg_dur = get_duration(bg, fp)
                bg_start = random.uniform(0, max(0.0, bg_dur - clip_len - 1)) if bg_dur > clip_len + 1 else 0.0
                out_file = os.path.join(out_dir, f"clip_{idx:02d}.mp4")

                self._log(f"[{idx}/{total}] Сборка {os.path.basename(out_file)}...")

                fc = (
                    f"[0:v]scale={out_w}:{top_h}:force_original_aspect_ratio=increase,crop={out_w}:{top_h}[top];"
                    f"[1:v]scale={out_w}:{bot_h}:force_original_aspect_ratio=increase,crop={out_w}:{bot_h}[bot];"
                    f"[top][bot]vstack=inputs=2[base]"
                )
                cmd = [
                    ff, "-y",
                    "-ss", str(start_sec), "-t", str(clip_len), "-i", media_ref,
                    "-ss", str(bg_start), "-t", str(clip_len), "-i", bg
                ]

                if banner and os.path.exists(banner):
                    bw = int(out_w * max(0.25, min(0.95, int(cfg.get("bannerScale", 65)) / 100.0)))
                    pos = cfg.get("bannerPos", "center")
                    if pos == "top":
                        y_expr = "110"
                    elif pos == "bottom":
                        y_expr = "H-h-160"
                    else:
                        y_expr = f"{top_h}-h/2"
                    cmd.extend(["-i", banner])
                    fc += f";[2:v]scale={bw}:-1[bnr];[base][bnr]overlay=(W-w)/2:{y_expr}[outv]"
                    vmap = "[outv]"
                else:
                    vmap = "[base]"

                cmd.extend([
                    "-filter_complex", fc,
                    "-map", vmap,
                    "-map", "0:a?",
                    "-c:v", "libx264", "-preset", preset, "-crf", crf,
                    "-c:a", "aac", "-b:a", "192k",
                    "-shortest",
                    out_file
                ])
                subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

                pct = 40 + int((idx / total) * 60)
                self._js(f"setProgress({pct}, 'Готово {idx} из {total}');")

            self._js("setStep('st_cut', 'done'); setProgress(100, 'Все ролики собраны!');")
            self._js("document.getElementById('statusPill').innerText = 'Готово';")
            self._log(f"ГОТОВО! Сохранено в: {out_dir}")
        except Exception as e:
            self._log(f"[Ошибка] {e}")


def main():
    tk_root = tk.Tk()
    tk_root.withdraw()
    api = BridgeAPI(tk_root)

    if HAS_WEBVIEW:
        win = webview.create_window(
            "STUDIO // Vertical Clips",
            html=HTML_UI,
            js_api=api,
            width=1280,
            height=820,
            min_size=(960, 640),
        )
        api.window = win
        webview.start()
    else:
        tk_root.deiconify()
        tk_root.title("STUDIO // Vertical Clips")
        tk_root.geometry("900x600")
        tk.Label(tk_root, text="Установите pywebview для запуска современного окна.", font=("Segoe UI", 13)).pack(pady=40)
        tk_root.mainloop()


if __name__ == "__main__":
    main()
