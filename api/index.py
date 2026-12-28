from flask import Flask, request, jsonify, redirect, Response
import yt_dlp
import re
import os
import base64
import tempfile

app = Flask(__name__)


# ==================================================
#  COOKIE HANDLER (env var → temp file)
# ==================================================
def get_cookie_file():
    """Vercel env var COOKIES_B64 (base64 of cookies.txt) থেকে cookie file বানাও"""
    b64 = os.environ.get("COOKIES_B64")
    if not b64:
        return None
    try:
        path = os.path.join(tempfile.gettempdir(), "cookies.txt")
        with open(path, "w", encoding="utf-8") as f:
            f.write(base64.b64decode(b64).decode("utf-8"))
        return path
    except Exception:
        return None


# ==================================================
#  PLATFORM DETECTION
# ==================================================
def detect_platform(url: str) -> str:
    u = url.lower()
    if "tiktok.com" in u:
        return "tiktok_story" if "/story/" in u else "tiktok"
    if "instagram.com" in u:
        return "instagram_story" if "/stories/" in u else "instagram"
    if "facebook.com" in u or "fb.watch" in u:
        return "facebook_story" if "/stories/" in u else "facebook"
    if "spotify.com" in u:
        return "spotify"
    if "youtu" in u:
        return "youtube"
    if "twitter.com" in u or "x.com" in u:
        return "twitter"
    # ---- Adult sites ----
    if "tarabox" in u or "tarabox.tv" in u:
        return "tarabox"
    if "xnxx.com" in u:
        return "xnxx"
    if "xhamster" in u:
        return "xhamster"
    if "xvideos.com" in u:
        return "xvideos"
    if "pornhub.com" in u:
        return "pornhub"
    return "unknown"


# ==================================================
#  YT-DLP OPTIONS
# ==================================================
def get_ydl_opts(platform: str, audio_only: bool = False):
    opts = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "noplaylist": True,
        "extract_flat": False,
        "cookiefile": get_cookie_file(),
        "http_headers": {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
            "Accept-Language": "en-US,en;q=0.9",
        },
        "geo_bypass": True,
        # adult sites এর জন্য কিছু extra robustness
        "nocheckcertificate": True,
        "extractor_retries": 2,
    }

    if audio_only or platform == "spotify":
        opts["format"] = "bestaudio/best"
    elif platform in ("tarabox", "xnxx", "xhamster", "xvideos", "pornhub"):
        # adult sites এ hls/mp4 মিশ্রিত থাকে, best combined নাও
        opts["format"] = "best[ext=mp4]/best"
    else:
        opts["format"] = "best[ext=mp4]/best[ext=webm]/best"

    return opts


# ==================================================
#  CORE EXTRACTOR
# ==================================================
def extract_video(url: str):
    platform = detect_platform(url)
    audio_only = platform == "spotify"

    with yt_dlp.YoutubeDL(get_ydl_opts(platform, audio_only)) as ydl:
        info = ydl.extract_info(url, download=False)

    if "entries" in info:
        info = info["entries"][0]

    formats = []
    for f in info.get("formats", []) or []:
        if f.get("url"):
            formats.append({
                "format_id": f.get("format_id"),
                "ext": f.get("ext"),
                "resolution": f.get("resolution") or (
                    f"{f.get('height')}p" if f.get("height") else None
                ),
                "filesize": f.get("filesize") or f.get("filesize_approx"),
                "vcodec": f.get("vcodec"),
                "acodec": f.get("acodec"),
                "url": f.get("url"),
            })

    # best direct url (video-with-audio prefer করো)
    download_url = info.get("url")
    for f in info.get("formats", []) or []:
        if (
            f.get("url")
            and (f.get("vcodec") not in (None, "none"))
            and (f.get("acodec") not in (None, "none"))
            and f.get("ext") == "mp4"
        ):
            download_url = f.get("url")
            break

    return {
        "success": True,
        "platform": platform,
        "title": info.get("title"),
        "thumbnail": info.get("thumbnail"),
        "duration": info.get("duration"),
        "uploader": info.get("uploader") or info.get("channel"),
        "view_count": info.get("view_count"),
        "webpage_url": info.get("webpage_url"),
        "download_url": download_url,
        "ext": info.get("ext"),
        "has_cookie": bool(get_cookie_file()),
        "formats": formats[:20],
    }


# ==================================================
#  ROUTES — API
# ==================================================
@app.route("/api", methods=["GET"])
@app.route("/api/download", methods=["GET"])
def download_api():
    url = request.args.get("url")
    if not url:
        return jsonify({"success": False, "error": "Missing ?url= parameter"}), 400
    if not re.match(r"^https?://", url):
        return jsonify({"success": False, "error": "Invalid URL"}), 400

    try:
        return jsonify(extract_video(url))
    except Exception as e:
        return jsonify({
            "success": False,
            "error": str(e),
            "hint": "Private/Story কনটেন্টে Cookie env (COOKIES_B64) সেট করো।"
        }), 500


# ==================================================
#  ROUTES — DIRECT DOWNLOAD (proxy)
# ==================================================
@app.route("/api/redirect", methods=["GET"])
def redirect_download():
    url = request.args.get("url")
    if not url:
        return jsonify({"error": "Missing ?url="}), 400
    try:
        info = extract_video(url)
        target = info.get("download_url")
        if not target:
            return jsonify({"error": "No direct url found"}), 404
        return redirect(target, code=302)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ==================================================
#  ROUTES — FRONTEND (HTML)
# ==================================================
@app.route("/", methods=["GET"])
def home():
    return Response(HTML_PAGE, mimetype="text/html")


# ==================================================
#  FRONTEND HTML — Premium 3D UI
# ==================================================
HTML_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1.0"/>
<title>🎬 Premium Video Downloader</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    font-family: -apple-system, "Segoe UI", Roboto, sans-serif;
    background: radial-gradient(circle at 20% 10%, #1e1b4b 0%, #0f0c29 40%, #000 100%);
    min-height: 100vh; display: flex; justify-content: center;
    padding: 40px 16px; color: #f1f5f9;
    perspective: 1400px;
  }
  .card {
    background: linear-gradient(145deg, rgba(30,30,60,.85), rgba(15,15,35,.95));
    backdrop-filter: blur(20px);
    border-radius: 24px; padding: 32px;
    width: 100%; max-width: 720px;
    box-shadow:
      0 30px 80px rgba(0,0,0,.7),
      0 0 0 1px rgba(255,255,255,.08) inset,
      0 8px 40px rgba(124,58,237,.35);
    transform-style: preserve-3d;
    animation: cardIn .7s cubic-bezier(.2,.8,.2,1);
  }
  @keyframes cardIn {
    from { opacity: 0; transform: rotateX(12deg) translateY(30px); }
    to   { opacity: 1; transform: rotateX(0) translateY(0); }
  }
  h1 {
    font-size: 28px; letter-spacing: .5px;
    background: linear-gradient(90deg,#a78bfa,#ec4899,#22d3ee);
    -webkit-background-clip: text; background-clip: text; color: transparent;
    text-shadow: 0 0 30px rgba(167,139,250,.4);
  }
  p.sub { color: #94a3b8; font-size: 14px; margin: 6px 0 22px; }
  .row { display: flex; gap: 10px; }
  input[type="text"] {
    flex: 1; padding: 15px 18px; border: 2px solid rgba(255,255,255,.12);
    border-radius: 14px; font-size: 15px; outline: none; color: #fff;
    background: rgba(255,255,255,.05);
    transition: all .25s; box-shadow: inset 0 2px 6px rgba(0,0,0,.4);
  }
  input[type="text"]:focus {
    border-color: #a78bfa;
    box-shadow: 0 0 0 4px rgba(167,139,250,.2), inset 0 2px 6px rgba(0,0,0,.4);
  }
  input::placeholder { color: #64748b; }
  button {
    padding: 15px 26px; border: none; border-radius: 14px;
    background: linear-gradient(135deg,#7c3aed,#ec4899);
    color: #fff; font-weight: 700; font-size: 15px; cursor: pointer;
    box-shadow: 0 10px 25px rgba(124,58,237,.5), 0 4px 10px rgba(236,72,153,.4);
    transition: transform .15s, box-shadow .25s;
  }
  button:hover { transform: translateY(-2px); box-shadow: 0 14px 32px rgba(124,58,237,.6); }
  button:active { transform: translateY(0); }
  button:disabled { background: #475569; box-shadow: none; cursor: not-allowed; }

  .badges { display: flex; flex-wrap: wrap; gap: 8px; margin: 16px 0 20px; }
  .badge {
    background: linear-gradient(135deg, rgba(167,139,250,.18), rgba(236,72,153,.18));
    border: 1px solid rgba(167,139,250,.35);
    color: #c4b5fd; font-size: 12px; font-weight: 600;
    padding: 5px 12px; border-radius: 20px;
    box-shadow: 0 4px 12px rgba(124,58,237,.2);
  }

  .result {
    margin-top: 26px; border-radius: 18px; padding: 20px;
    background: linear-gradient(145deg, rgba(255,255,255,.06), rgba(255,255,255,.02));
    border: 1px solid rgba(255,255,255,.1);
    box-shadow: 0 20px 50px rgba(0,0,0,.5), inset 0 1px 0 rgba(255,255,255,.08);
    display: none; transform-style: preserve-3d;
    animation: resIn .5s cubic-bezier(.2,.8,.2,1);
  }
  @keyframes resIn {
    from { opacity:0; transform: translateY(20px) scale(.97); }
    to   { opacity:1; transform: translateY(0) scale(1); }
  }
  .result.show { display: block; }

  .player-wrap {
    position: relative; border-radius: 14px; overflow: hidden;
    margin-bottom: 16px; background: #000;
    box-shadow: 0 15px 40px rgba(0,0,0,.6), 0 0 0 1px rgba(255,255,255,.08);
    aspect-ratio: 16/9;
  }
  .player-wrap video { width: 100%; height: 100%; object-fit: contain; display: block; }
  .thumb { width: 100%; border-radius: 14px; margin-bottom: 16px;
           box-shadow: 0 15px 40px rgba(0,0,0,.6); }

  .result h3 {
    font-size: 17px; margin-bottom: 10px; line-height: 1.4;
    color: #f8fafc;
  }
  .meta {
    display: flex; flex-wrap: wrap; gap: 12px;
    font-size: 13px; color: #94a3b8; margin-bottom: 16px;
  }
  .meta span { display: inline-flex; align-items: center; gap: 5px; }

  .btn-row { display: flex; gap: 10px; flex-wrap: wrap; margin-top: 6px; }
  .dl-btn {
    display: inline-flex; align-items: center; justify-content: center; gap: 8px;
    padding: 13px 22px; border-radius: 12px; text-decoration: none;
    font-weight: 700; font-size: 14px; color: #fff;
    background: linear-gradient(135deg,#16a34a,#22c55e);
    box-shadow: 0 10px 24px rgba(22,163,74,.45);
    transition: transform .15s, box-shadow .25s;
    border: none; cursor: pointer;
  }
  .dl-btn:hover { transform: translateY(-2px); box-shadow: 0 14px 30px rgba(22,163,74,.6); }
  .dl-btn.alt {
    background: linear-gradient(135deg,#0ea5e9,#06b6d4);
    box-shadow: 0 10px 24px rgba(14,165,233,.45);
  }
  .dl-btn.alt:hover { box-shadow: 0 14px 30px rgba(14,165,233,.6); }

  .error { color: #f87171; font-size: 14px; margin-top: 14px; font-weight: 500; }
  .loader {
    width: 34px; height: 34px;
    border: 4px solid rgba(255,255,255,.15);
    border-top-color: #a78bfa; border-right-color: #ec4899;
    border-radius: 50%; animation: spin .9s linear infinite;
    margin: 26px auto 0; display: none;
    box-shadow: 0 0 20px rgba(167,139,250,.5);
  }
  .loader.show { display: block; }
  @keyframes spin { to { transform: rotate(360deg); } }

  select {
    width: 100%; padding: 13px 16px; border-radius: 12px;
    border: 2px solid rgba(255,255,255,.12); margin-top: 12px;
    font-size: 14px; color: #f1f5f9; background: rgba(255,255,255,.05);
    outline: none; cursor: pointer; font-weight: 500;
  }
  select option { background: #1e1b4b; color: #fff; }
  select:focus { border-color: #a78bfa; }

  @media (max-width: 480px) {
    .row { flex-direction: column; }
    h1 { font-size: 22px; }
    .card { padding: 22px; }
  }
</style>
</head>
<body>
<div class="card">
  <h1>🎬 Premium Video Downloader</h1>
  <p class="sub">TikTok · Instagram · Facebook · Spotify · YouTube · Tarabox · XNXX · XHamster · XVideos — Story সহ</p>

  <div class="badges">
    <span class="badge">TikTok</span>
    <span class="badge">TikTok Story</span>
    <span class="badge">Instagram Reel</span>
    <span class="badge">Insta Story</span>
    <span class="badge">Facebook</span>
    <span class="badge">FB Story</span>
    <span class="badge">Spotify</span>
    <span class="badge">YouTube</span>
    <span class="badge">Tarabox</span>
    <span class="badge">XNXX</span>
    <span class="badge">XHamster</span>
    <span class="badge">XVideos</span>
    <span class="badge">Pornhub</span>
  </div>

  <div class="row">
    <input id="url" type="text" placeholder="🔗 Video link এখানে পেস্ট করো..."/>
    <button id="go">Download</button>
  </div>

  <div class="loader" id="loader"></div>
  <div class="error" id="err"></div>
  <div class="result" id="res"></div>
</div>

<script>
const $ = id => document.getElementById(id);
const res = $('res'), err = $('err'), loader = $('loader'), go = $('go');

go.addEventListener('click', fetchVideo);
$('url').addEventListener('keydown', e => { if (e.key === 'Enter') fetchVideo(); });

async function fetchVideo() {
  const u = $('url').value.trim();
  if (!u) return;
  err.textContent = '';
  res.classList.remove('show');
  loader.classList.add('show');
  go.disabled = true;

  try {
    const r = await fetch('/api?url=' + encodeURIComponent(u));
    const d = await r.json();

    if (!d.success) {
      err.textContent = '❌ ' + (d.error || 'Failed');
      loader.classList.remove('show');
      go.disabled = false;
      return;
    }
    renderResult(d, u);
  } catch (e) {
    err.textContent = '❌ ' + e.message;
  } finally {
    loader.classList.remove('show');
    go.disabled = false;
  }
}

function fmtSize(bytes) {
  if (!bytes) return '';
  const mb = bytes / (1024 * 1024);
  return mb > 1024 ? (mb/1024).toFixed(2)+' GB' : mb.toFixed(1)+' MB';
}
function fmtDur(s) {
  if (!s) return '';
  const m = Math.floor(s/60), sec = Math.floor(s%60);
  return m + ':' + String(sec).padStart(2,'0');
}

function renderResult(d, originalUrl) {
  const proxy = '/api/redirect?url=' + encodeURIComponent(originalUrl);
  const formats = (d.formats || []).filter(f =>
    f.ext === 'mp4' || f.ext === 'm4a' || f.ext === 'mp3' || f.ext === 'webm'
  );

  let html = '';

  // ---- Inline Video Player (যদি direct video URL থাকে) ----
  const playSrc = d.download_url || (formats[0] && formats[0].url);
  if (playSrc && d.ext !== 'mp3' && d.ext !== 'webm' && d.platform !== 'spotify') {
    html += `
      <div class="player-wrap">
        <video controls preload="metadata"
               poster="${d.thumbnail || ''}"
               src="${playSrc}">
          Your browser does not support video.
        </video>
      </div>`;
  } else if (d.thumbnail) {
    html += `<img class="thumb" src="${d.thumbnail}" alt="thumb"/>`;
  }

  html += `<h3>${d.title || 'Video'}</h3>`;
  html += `<div class="meta">`;
  if (d.platform)   html += `<span>📱 ${d.platform}</span>`;
  if (d.uploader)   html += `<span>👤 ${d.uploader}</span>`;
  if (d.duration)   html += `<span>⏱ ${fmtDur(d.duration)}</span>`;
  if (d.view_count) html += `<span>👁 ${d.view_count.toLocaleString()}</span>`;
  html += `</div>`;

  html += `<div class="btn-row">`;
  html += `<a class="dl-btn" href="${proxy}" target="_blank">⬇️ Best Quality Download</a>`;
  html += `</div>`;

  if (formats.length) {
    html += `<select id="fmtSel">`;
    formats.forEach((f) => {
      const label = `${f.resolution || f.ext} · ${f.ext}` + (f.filesize ? ` · ${fmtSize(f.filesize)}` : '');
      html += `<option value="${f.url}">${label}</option>`;
    });
    html += `</select>`;
    html += `<div class="btn-row">
      <a class="dl-btn alt" id="dlCustom" target="_blank">⬇️ Selected Format Download</a>
      <button class="dl-btn alt" id="playCustom" type="button">▶️ Play Selected</button>
    </div>`;
  }

  res.innerHTML = html;
  res.classList.add('show');

  const sel = $('fmtSel'), custom = $('dlCustom'), playCustom = $('playCustom');
  if (sel && custom) {
    const update = () => {
      custom.href = sel.value;
      if (playCustom) playCustom.dataset.src = sel.value;
    };
    update();
    sel.onchange = update;
    if (playCustom) {
      playCustom.onclick = () => {
        const src = playCustom.dataset.src;
        if (!src) return;
        const wrap = res.querySelector('.player-wrap video') || res.querySelector('video');
        if (wrap) { wrap.src = src; wrap.play(); }
      };
    }
  }
}
</script>
</body>
</html>
"""


# Vercel entry
handler = app


if __name__ == "__main__":
    app.run(debug=True, port=5000)
