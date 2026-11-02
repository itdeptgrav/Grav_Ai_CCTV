"""Playback page (served at /playback): recorded footage from the NVRs, laid out like a
media player.

Compact filter header (From / To in NVR time, quick presets, cameras with search /
Select all / Clear) -> POST /api/playback/search -> per-camera result + recording
availability (segments on the office LAN) -> the player: the video first (one camera
large, several in a grid with per-camera controls on the picture), the controls right
under it (seek bar with the recorded parts, the gaps and the days; -10 s / play /
pause / +10 s, the time, speed 1x / 2x / 4x with what fast playback shows, sound, full
screen), then the recordings per camera. ONE WebSocket (/api/playback/ws?sid=...)
brings JPEG frames that carry their RECORDED time, the chosen camera's G.711 audio and
the session state. One shared timeline: seek / pause / speed act on every camera
shown. Times are always NVR time (IST), whatever the browser's own time zone. No NVR
credential or RTSP URL ever reaches this page. All names are rendered with
textContent, never as HTML.
"""
from ui_theme import render

PLAYBACK_PAGE = render(r"""<!doctype html>
<html lang=en>
<head>
<meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name=color-scheme content=dark>
<meta name=theme-color content="#0a0c10">
<title>Playback · GRAV CCTV</title>
<link rel=icon href="{{FAVICON}}">
<style>
/*@theme*/
body{min-height:100vh}
.nav{display:flex;gap:4px;padding:3px;border-radius:var(--r);background:var(--surface-2);border:1px solid var(--border)}
.nav a{height:32px;padding:0 12px;border-radius:8px;display:inline-flex;align-items:center;gap:7px;text-decoration:none;
  color:var(--text-2);font-weight:500;font-size:13.5px}
.nav a:hover{background:var(--surface-3);color:var(--text)}
.nav a.on{background:var(--surface-4);color:var(--text);box-shadow:inset 0 0 0 1px var(--border-3)}
.wrap{max-width:1680px;margin:0 auto;padding:12px max(16px,var(--sar)) 28px max(16px,var(--sal))}
.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
.who{display:inline-flex;align-items:center;gap:8px;margin-left:10px;font-size:12.5px;color:var(--text-2);white-space:nowrap}
.who .wn{max-width:160px;overflow:hidden;text-overflow:ellipsis}
.who a{color:var(--text-2)} .who a:hover{color:var(--text)}

/* ── filter header: one compact row ───────────────────────────────────────── */
.filter{display:flex;flex-wrap:wrap;align-items:center;gap:10px 12px;padding:10px 12px;border-radius:var(--r-lg);
  background:var(--surface);border:1px solid var(--border)}
.fg{display:flex;align-items:center;gap:7px;min-width:0}
.fg>label,.flab{font-size:11px;font-weight:600;letter-spacing:.06em;text-transform:uppercase;color:var(--muted)}
.dt{display:flex;gap:4px}
input[type=date],input[type=time]{height:34px;padding:0 8px;border-radius:var(--r-sm);border:1px solid var(--border-2);
  background:var(--bg);color:var(--text);font:13.5px var(--font);font-variant-numeric:tabular-nums;color-scheme:dark}
input[type=date]:hover,input[type=time]:hover{border-color:var(--border-3)}
input[type=date]:focus,input[type=time]:focus{outline:none;border-color:var(--accent);box-shadow:0 0 0 3px var(--accent-soft)}
.fsep{width:1px;height:26px;background:var(--border)}
.presets{display:flex;gap:4px;flex-wrap:wrap}
.presets button{height:30px;padding:0 11px;border-radius:15px;font-size:12.5px;background:var(--surface-2);color:var(--text-2)}
.presets button:hover:not(:disabled){color:var(--text)}
#searchBtn{margin-left:auto;height:36px}
.fmeta{flex-basis:100%;display:flex;flex-wrap:wrap;align-items:center;gap:4px 14px;margin-top:-2px}
.tzn{font-size:12px;color:var(--muted)}
.errmsg{display:flex;gap:8px;align-items:center;color:#fca5a5;font-size:13px}
.errmsg .ic{color:#f87171}

/* camera picker */
.picker{position:relative}
#camBtn{height:34px;min-width:180px;justify-content:flex-start}
#camBtn .cnt{flex:1;text-align:left;color:var(--text);font-weight:500;overflow:hidden;text-overflow:ellipsis;max-width:220px}
#camBtn .ic{color:var(--muted)}
.panel{position:absolute;z-index:40;top:calc(100% + 6px);left:0;width:340px;max-width:calc(100vw - 32px);max-height:420px;
  display:flex;flex-direction:column;border-radius:var(--r-lg);background:var(--surface-2);border:1px solid var(--border-3);box-shadow:var(--shadow)}
.panel .ph{display:flex;gap:6px;padding:10px;border-bottom:1px solid var(--border)}
.panel .ph input{flex:1}
.panel .pa{display:flex;gap:6px;padding:8px 10px;border-bottom:1px solid var(--border)}
.plist{overflow:auto;padding:6px}
.opt{display:flex;align-items:center;gap:10px;padding:7px 8px;border-radius:8px;cursor:pointer}
.opt:hover{background:var(--surface-3)}
.opt input{width:16px;height:16px;accent-color:var(--accent)}
.opt .on{display:flex;flex-direction:column;min-width:0;line-height:1.25}
.opt .on b{font-weight:600;font-size:13.5px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.opt .on small{color:var(--muted);font-size:11.5px}

/* ── session line: what was searched, what was found ─────────────────────── */
.session{margin-top:12px;display:flex;flex-wrap:wrap;align-items:center;gap:8px 14px}
.session .iv{font-weight:600;font-size:14px;font-variant-numeric:tabular-nums}
.snote{flex-basis:100%;font-size:12.5px;color:#fde68a}
.chips{display:flex;flex-wrap:wrap;gap:6px}
.chip{display:inline-flex;align-items:center;gap:6px;height:24px;padding:0 10px;border-radius:12px;font-size:12px;
  background:var(--surface-3);border:1px solid var(--border-2);color:var(--text-2)}
.chip.ok{background:var(--ok-soft);border-color:rgba(34,197,94,.35);color:#bbf7d0}
.chip.part{background:var(--warn-soft);border-color:rgba(245,158,11,.35);color:#fde68a}
.chip.no{background:var(--surface-2);border-color:var(--border-2);color:var(--muted)}
.chip.bad{background:var(--bad-soft);border-color:rgba(239,68,68,.35);color:#fecaca}

/* ── the player: video first, the controls right under it ─────────────────── */
.player{position:relative;margin-top:10px;display:flex;flex-direction:column;border-radius:var(--r-lg);overflow:hidden;
  background:#05070a;border:1px solid var(--border);box-shadow:0 12px 32px rgba(0,0,0,.38)}
.screen{padding:8px}
/* the grid fits the window (the controls stay in view): 16:9 tiles, rows x tile height <= --h */
.grid{--h:calc(100vh - 350px);display:grid;gap:8px;margin:0 auto}
.grid.g1{grid-template-columns:1fr}
.grid.g2{grid-template-columns:repeat(2,1fr);max-width:max(min(100%,720px),calc(var(--h) * 32 / 9 + 8px))}
.grid.g4{grid-template-columns:repeat(2,1fr);max-width:max(min(100%,720px),calc((var(--h) - 8px) * 16 / 9 + 8px))}
.grid.g6{grid-template-columns:repeat(3,1fr);max-width:max(min(100%,720px),calc((var(--h) - 8px) * 24 / 9 + 16px))}
.player:fullscreen .grid{--h:calc(100vh - 150px);width:100%}   /* (a flex item there: without a width it shrinks to 0) */
.player.focus .grid{grid-template-columns:1fr}
.player.focus .ptile:not(.fo){display:none}
.ptile{position:relative;border-radius:10px;overflow:hidden;background:#000;box-shadow:0 0 0 1px rgba(255,255,255,.07);
  transition:box-shadow .15s}
.ptile:hover{box-shadow:0 0 0 1px rgba(255,255,255,.2)}
.ptile.aud{box-shadow:0 0 0 2px var(--accent),0 0 18px rgba(79,140,255,.28)}
.pvid{position:relative;aspect-ratio:16/9;background:#000}
/* one camera (or one enlarged): as large as the window allows with the controls in view, 16:9, centred */
.grid.g1 .pvid,.player.focus .ptile.fo .pvid{width:min(100%,calc((100vh - 350px) * 16 / 9));min-width:min(100%,480px);margin:0 auto}
.pvid canvas{position:absolute;inset:0;width:100%;height:100%;object-fit:contain}
/* labels stay clear of where CCTV cameras print their own date / time (top left) and name (bottom right) */
.pover{z-index:1} .ptop,.pbadge,.pinfo{z-index:2} .pctl{z-index:3}
.ptop{position:absolute;right:8px;top:8px;display:flex;align-items:center;gap:6px;pointer-events:none}
/* while a camera plays normally its picture is left clear (cameras print their own date / time in any
   corner): the chips show on hover, when its state changes and for a few seconds after a 2x / 4x change */
.ptop,.pbadge{transition:opacity .25s}
@media (hover:hover){.ptile:not(:hover):not(.notice) .ptop,.ptile:not(:hover):not(.notice) .pbadge{opacity:0}}
.pinfo{position:absolute;left:8px;bottom:8px;max-width:calc(100% - 130px);display:flex;flex-direction:column;gap:1px;
  padding:5px 9px 6px;border-radius:8px;background:rgba(0,0,0,.62);pointer-events:none;line-height:1.25}
.pinfo .pname{display:flex;align-items:baseline;gap:7px;min-width:0}
.pinfo b{font-size:13px;font-weight:600;color:#fff;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.pinfo .pm{font-size:10.5px;color:rgba(255,255,255,.58);white-space:nowrap}
.pstat{font-size:11px;font-weight:600;padding:2px 8px;border-radius:10px;background:rgba(0,0,0,.6);color:#e5e7eb;white-space:nowrap}
.pstat.ok{background:rgba(34,197,94,.24);color:#bbf7d0} .pstat.warn{background:rgba(245,158,11,.24);color:#fde68a}
.pstat.bad{background:rgba(239,68,68,.26);color:#fecaca} .pstat.info{background:rgba(79,140,255,.24);color:#dbeafe}
.pachip{display:inline-flex;align-items:center;gap:4px;font-size:11px;padding:2px 7px;border-radius:10px;
  background:rgba(0,0,0,.6);color:rgba(255,255,255,.78);white-space:nowrap}
.pachip .ic{width:12px;height:12px}
.pachip.on{background:rgba(79,140,255,.3);color:#fff} .pachip.warn{background:rgba(245,158,11,.24);color:#fde68a}
.pbadge{position:absolute;right:8px;top:34px;font-size:11px;font-weight:600;padding:2px 8px;border-radius:6px;pointer-events:auto}
.pbadge.smooth{background:rgba(20,83,45,.85);color:#bbf7d0}
.pbadge.scan{background:rgba(120,72,6,.88);color:#fde68a}
.pover{position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:8px;
  padding:16px 16px 58px;text-align:center;color:#e5e7eb;font-size:13.5px;background:rgba(5,7,10,.66)}
.ptile{container-type:inline-size}
@container (max-width:560px){.pover{gap:5px;font-size:12.5px;padding-top:8px}.pover .sub{display:none}
  .pover .acts button{height:26px;padding:0 8px;font-size:11.5px}}
.pover>.ic{width:26px;height:26px;color:var(--muted)}
.pover.info>.ic{color:#93c5fd} .pover.bad>.ic{color:#f87171} .pover.warn>.ic{color:#fbbf24}
.pover .sub{font-size:12px;color:var(--muted);max-width:360px}
.pover .acts{display:flex;gap:8px;flex-wrap:wrap;justify-content:center;margin-top:4px}
.pts{font:600 12.5px/1.25 var(--font);font-variant-numeric:tabular-nums;color:#fff;letter-spacing:.02em}
.pctl{position:absolute;right:8px;bottom:8px;display:flex;gap:4px;opacity:0;transition:opacity .15s}
.ptile:hover .pctl,.ptile:focus-within .pctl,.ptile.aud .pctl,.player.focus .pctl{opacity:1}
@media (hover:none){.pctl{opacity:1}}
.pctl button{background:rgba(0,0,0,.62);border-color:rgba(255,255,255,.16);color:#fff}
.pctl button:hover:not(:disabled){background:rgba(0,0,0,.85);border-color:rgba(255,255,255,.35)}
.pctl button.on{color:#9cc0ff;border-color:var(--accent)}
/* the large picture (one camera, or one enlarged): -10 s / play-pause / +10 s in its centre while the mouse moves
   over it (hidden again after 2.5 s still, or when it leaves), like a desktop video player. They call the same
   skip / play as the control bar, so gaps, midnight, speed and sound behave exactly as there. */
.pmid{position:absolute;left:50%;top:50%;z-index:3;display:none;align-items:center;gap:clamp(14px,4cqi,36px);
  transform:translate(-50%,-50%) scale(.94);opacity:0;pointer-events:none;transition:opacity .2s,transform .2s}
.grid.g1 .pmid,.player.focus .ptile.fo .pmid{display:flex}
.ptile.mid .pmid{opacity:1;transform:translate(-50%,-50%);pointer-events:auto}
.ptile.midoff .pvid{cursor:none}
.pmid button{position:relative;display:grid;place-items:center;width:clamp(44px,7cqi,58px);height:clamp(44px,7cqi,58px);padding:0;
  border-radius:50%;border:1px solid rgba(255,255,255,.18);background:rgba(10,12,16,.46);color:#fff;
  backdrop-filter:blur(6px);-webkit-backdrop-filter:blur(6px);box-shadow:0 4px 18px rgba(0,0,0,.35);
  transition:background .15s,border-color .15s,transform .12s}
.pmid button:hover{background:rgba(10,12,16,.7);border-color:rgba(255,255,255,.42);transform:scale(1.07)}
.pmid button:active{transform:scale(.95)}
.pmid button:focus-visible{outline:2px solid var(--accent);outline-offset:3px}
.pmid .pmplay{width:clamp(56px,9cqi,74px);height:clamp(56px,9cqi,74px);background:rgba(79,140,255,.5);border-color:rgba(156,192,255,.5)}
.pmid .pmplay:hover{background:rgba(79,140,255,.72)}
.pmid .ic{width:42%;height:42%}
.pmid use[href="#i-play"]{fill:currentColor}
.pmid .pmn{position:absolute;bottom:13%;font:700 9.5px/1 var(--font);letter-spacing:.02em;color:rgba(255,255,255,.85)}
.pmid .pmb .ic{margin-top:-14%}

/* control bar */
.controls{padding:8px 14px 12px;background:linear-gradient(#0e121a,#0b0e14);border-top:1px solid var(--border)}
.seekrow{display:flex;align-items:center;gap:12px}
.tfrom,.tto{font:600 12px/1 var(--font);font-variant-numeric:tabular-nums;color:var(--muted);white-space:nowrap;min-width:64px}
.tto{text-align:right}
.strack{position:relative;flex:1;height:28px;cursor:pointer;touch-action:none;outline-offset:4px}
.strack .rail,.strack .segs i,.strack .fill{position:absolute;top:11px;height:6px;transition:top .1s,height .1s}
.strack .rail{left:0;right:0;border-radius:3px;background:repeating-linear-gradient(135deg,#232a36 0 5px,#171b23 5px 10px)}
.strack.unk .rail{background:#273042}
.strack .segs i{background:#2c4f86;border-radius:2px}
.strack .fill{left:0;border-radius:3px;background:var(--accent);opacity:.92}
.strack:hover .rail,.strack:hover .segs i,.strack:hover .fill{top:10px;height:8px}
.strack .knob{position:absolute;top:6px;width:16px;height:16px;margin-left:-8px;border-radius:50%;background:#fff;
  box-shadow:0 0 0 3px var(--accent-soft),0 2px 6px rgba(0,0,0,.5);transition:transform .1s}
.strack:hover .knob,.strack:focus-visible .knob{transform:scale(1.15)}
.strack .day{position:absolute;top:5px;bottom:5px;width:2px;margin-left:-1px;border-radius:1px;background:rgba(255,255,255,.4);pointer-events:none}
.ticks{position:relative;height:15px;margin:1px 76px 0;font-size:10.5px;color:var(--muted);font-variant-numeric:tabular-nums}
.ticks .tk{position:absolute;top:0;transform:translateX(-50%);white-space:nowrap}
.ticks .tk.dayk{color:#cbd5e1;font-weight:600}
.ctlrow{display:flex;align-items:center;flex-wrap:wrap;gap:10px 16px;margin-top:6px}
.cgroup{display:flex;align-items:center;gap:6px}
.playbtn{width:46px;height:46px;border-radius:50%;padding:0}
.playbtn .ic{width:20px;height:20px}
.playbtn use[href="#i-play"]{fill:currentColor}
.now{display:flex;flex-direction:column;line-height:1.2;min-width:150px}
.now b{font-size:21px;font-weight:650;font-variant-numeric:tabular-nums;letter-spacing:.01em}
.now small{color:var(--muted);font-size:11.5px}
.speed{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.seg{display:inline-flex;padding:3px;gap:3px;border-radius:var(--r);background:var(--surface-2);border:1px solid var(--border)}
.seg button{height:28px;min-width:42px;padding:0 10px;border:0;background:transparent;color:var(--text-2);font-variant-numeric:tabular-nums}
.seg button[aria-pressed=true]{background:var(--accent);color:#fff}
.mode{font-size:12px;font-weight:500;padding:4px 9px;border-radius:8px;white-space:nowrap}
.mode.smooth{background:var(--ok-soft);color:#86efac}
.mode.scan{background:var(--warn-soft);color:#fcd34d}
.abox{display:flex;align-items:center;gap:8px;min-width:0}
.abox #audBtn.on{color:var(--accent-2);border-color:var(--accent)}
#vol{width:110px;accent-color:var(--accent)}
.atx{font-size:12px;color:var(--text-2);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:340px}
.atx.warn{color:#fcd34d}
.pgnav{display:flex;align-items:center;gap:6px;font-size:12.5px;color:var(--text-2)}
.player:fullscreen{border:0;border-radius:0;background:#000}
.player:fullscreen .screen{flex:1;min-height:0;display:flex;flex-direction:column;justify-content:center}
.player:fullscreen .grid.g1 .pvid,.player:fullscreen.focus .ptile.fo .pvid{width:min(100%,calc((100vh - 150px) * 16 / 9))}

/* ── recordings per camera ────────────────────────────────────────────────── */
.card{margin-top:12px;padding:12px 14px;border-radius:var(--r-lg);background:var(--surface);border:1px solid var(--border)}
.chead{display:flex;flex-wrap:wrap;align-items:baseline;gap:4px 12px;margin-bottom:8px}
.chead b{font-size:13.5px}
.legend{display:inline-flex;align-items:center;gap:6px;font-size:11.5px;color:var(--muted)}
.legend i{display:inline-block;width:18px;height:8px;border-radius:2px;background:#2563eb}
.legend i.gap{background:repeating-linear-gradient(135deg,#2a3240 0 4px,#171c25 4px 8px)}
.tlrow{display:grid;grid-template-columns:180px 1fr;gap:10px;align-items:center;height:20px;margin-bottom:3px}
.tlrow .tn{font-size:12px;color:var(--text-2);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.tlrow.cur .tn{color:#9cc0ff;font-weight:600}
.bar{position:relative;height:10px;border-radius:5px;background:repeating-linear-gradient(135deg,#1b212c 0 6px,#171c25 6px 12px);overflow:hidden;cursor:pointer}
.bar i{position:absolute;top:0;bottom:0;background:linear-gradient(#3b82f6,#2563eb);border-radius:3px}
.bar.unk{background:var(--surface-3)} .bar.unk::after{content:"recorded -- gap details only on the office network";position:absolute;inset:0;
  font-size:10px;line-height:10px;color:var(--muted);padding-left:6px}
.bar.srch::after{content:"searching recordings…"}
.bar .day{position:absolute;top:0;bottom:0;width:1px;background:rgba(255,255,255,.3);z-index:1}
.tlticks{margin:3px 0 0 190px}
#recs{position:relative}
.tlhead{position:absolute;width:2px;margin-left:-1px;border-radius:1px;background:#fff;box-shadow:0 0 0 1px rgba(79,140,255,.6);pointer-events:none}
.tltip{position:fixed;z-index:80;transform:translate(-50%,-100%);padding:4px 9px;border-radius:7px;text-align:center;
  background:var(--surface-4);border:1px solid var(--border-3);box-shadow:0 4px 14px rgba(0,0,0,.45);white-space:nowrap;
  pointer-events:none;line-height:1.3}
.tltip b{display:block;font-size:12.5px;font-weight:600;font-variant-numeric:tabular-nums}
.tltip small{display:block;font-size:11px;color:#fcd34d}
.tlline{position:fixed;z-index:79;width:1px;background:rgba(255,255,255,.55);pointer-events:none}

.banner{margin-top:12px;display:flex;gap:10px;align-items:center;padding:10px 14px;border-radius:var(--r);
  background:var(--warn-soft);border:1px solid rgba(245,158,11,.35);color:#fde68a;font-size:13px}
.empty{margin-top:16px;display:flex;flex-direction:column;align-items:center;gap:6px;padding:48px 16px;text-align:center;
  color:var(--muted);border:1px dashed var(--border-2);border-radius:var(--r-lg);background:rgba(16,20,27,.5)}
.empty b{display:block;color:var(--text-2);font-size:15px}
@media (max-width:980px){.grid.g6{grid-template-columns:repeat(2,1fr);max-width:max(min(100%,720px),calc((var(--h) - 16px) * 32 / 27 + 8px))}
  .tlrow{grid-template-columns:120px 1fr}.tlticks{margin-left:130px}}
@media (max-width:720px){
  .grid.g2,.grid.g4,.grid.g6{grid-template-columns:1fr;max-width:none}.hide-sm{display:none}
  .fsep{display:none} #searchBtn{margin-left:0;flex:1}
  .tfrom,.tto{display:none} .ticks{margin:1px 0 0}
  .now{min-width:0} .now b{font-size:18px} #vol{width:84px} .atx{max-width:200px}
  .grid.g1 .pvid,.player.focus .ptile.fo .pvid{width:100%;min-width:0}
}
</style>
</head>
<body>
<!--@icons-->
<header class=appbar>
  <div class=brand>
    <span class=logo><svg class=ic><use href="#i-cam"/></svg></span>
    <span class=brand-txt><b>GRAV CCTV</b><small>Recorded playback</small></span>
  </div>
  <span class=grow></span>
  <nav class=nav aria-label="CCTV sections">
    <a id=navLive href="/"><svg class=ic><use href="#i-grid"/></svg><span class=hide-sm>Live view</span></a>
    <a class=on href="#" aria-current=page><svg class=ic><use href="#i-history"/></svg><span class=hide-sm>Playback</span></a>
    <a id=navSettings href="/settings"><svg class=ic><use href="#i-sliders"/></svg><span class=hide-sm>Settings</span></a>
  </nav>
  <span class=who id=who hidden><span class="wn hide-sm" id=whoName></span><a href="/logout">Sign out</a></span>
</header>
<main class=wrap>
  <section class=filter aria-label="Search recordings">
    <div class=fg><label for=fromD>From</label><div class=dt><input type=date id=fromD><input type=time id=fromT step=1></div></div>
    <div class=fg><label for=toD>To</label><div class=dt><input type=date id=toD><input type=time id=toT step=1></div></div>
    <span class=fsep></span>
    <div class=presets aria-label="Quick ranges">
      <button class=sm data-min=15>Last 15 min</button><button class=sm data-min=30>Last 30 min</button>
      <button class=sm data-min=60>Last 1 hour</button><button class=sm data-min=today>Today</button></div>
    <span class=fsep></span>
    <div class="fg picker">
      <button id=camBtn aria-haspopup=listbox aria-expanded=false aria-label="Cameras"><svg class=ic><use href="#i-cam"/></svg><span class=cnt id=camCnt>Select cameras</span><svg class=ic><use href="#i-down"/></svg></button>
      <div class=panel id=panel hidden>
        <div class=ph><input type=search id=camSearch placeholder="Search cameras (e.g. HR)" aria-label="Search cameras"></div>
        <div class=pa><button class=sm id=selAll><svg class=ic><use href="#i-check"/></svg>Select all</button><button class="sm ghost" id=selNone>Clear</button></div>
        <div class=plist id=plist role=listbox aria-multiselectable=true></div>
      </div>
    </div>
    <button class=primary id=searchBtn><svg class=ic><use href="#i-search"/></svg>Search recordings</button>
    <div class=fmeta><span class=tzn id=tzn>Times are NVR time</span>
      <div class=errmsg id=err hidden><svg class=ic><use href="#i-alert"/></svg><span id=errTx></span></div></div>
  </section>

  <div class=banner id=banner hidden><svg class=ic><use href="#i-alert"/></svg><span id=bannerTx></span></div>

  <section class=session id=summary hidden aria-label="Search result">
    <span class=iv id=sumIv></span><span id=sumCnt class=hint></span><div class=chips id=chips></div>
    <div class=snote id=sumNote hidden></div>
  </section>

  <section class=player id=stage hidden aria-label="Player">
    <div class=screen><div class=grid id=grid></div></div>
    <div class=controls>
      <div class=seekrow>
        <span class=tfrom id=tFrom></span>
        <div class=strack id=strack role=slider aria-label="Playback position" tabindex=0>
          <div class=rail></div><div class=segs id=ssegs></div><div class=fill id=sfill></div><div class=knob id=sknob></div>
        </div>
        <span class=tto id=tTo></span>
      </div>
      <div class=ticks id=ticks></div>
      <div class=ctlrow>
        <div class=cgroup>
          <button class="icon ghost" id=backBtn title="Back 10 s (←, Shift: 10 min)" aria-label="Back 10 seconds"><svg class=ic><use href="#i-skipb"/></svg></button>
          <button class="primary playbtn" id=playBtn aria-label="Pause" title="Pause (Space)"><svg class=ic><use href="#i-pause"/></svg><span class=sr id=playTx>Pause</span></button>
          <button class="icon ghost" id=fwdBtn title="Forward 10 s (→, Shift: 10 min)" aria-label="Forward 10 seconds"><svg class=ic><use href="#i-skip"/></svg></button>
        </div>
        <div class=now><b id=nowT>--:--:--</b><small id=nowD></small></div>
        <div class=speed><div class=seg role=radiogroup aria-label="Playback speed" id=speedSeg></div>
          <span class=mode id=speedNote hidden></span></div>
        <span class=grow></span>
        <div class=abox id=abox hidden><button class="icon sm" id=audBtn aria-label="Listen"><svg class=ic><use href="#i-mute"/></svg></button>
          <input id=vol type=range min=0 max=100 step=1 aria-label="Volume" title="Volume (50 % = the camera's own level; quiet microphones are raised automatically)">
          <span class=atx id=audTx></span></div>
        <div class=pgnav id=pgnav hidden><button class="icon sm" id=pgPrev aria-label="Previous cameras"><svg class=ic><use href="#i-left"/></svg></button><span id=pgTx></span><button class="icon sm" id=pgNext aria-label="Next cameras"><svg class=ic><use href="#i-right"/></svg></button></div>
        <button class="icon ghost" id=fsBtn title="Full screen (F)" aria-label="Full screen"><svg class=ic><use href="#i-max"/></svg></button>
      </div>
    </div>
    <div class=tlline id=tlLine hidden></div>
    <div class=tltip id=tlTip hidden><b id=tlTipT></b><small id=tlTipS hidden>No recording</small></div>
  </section>

  <section class=card id=recs hidden aria-label="Recordings per camera">
    <div class=chead><b>Recordings</b><span class=legend><i></i>recorded</span><span class=legend><i class=gap></i>no recording</span>
      <span class=hint>hover for the date and time · click to go there</span></div>
    <div class=tl id=tl></div>
    <div class="ticks tlticks" id=tlTicks></div>
    <div class=tlhead id=tlHead hidden></div>
  </section>
  <div class=empty id=empty><b>Recorded footage</b>Choose a time range and cameras, then Search recordings.</div>
</main>

<template id=tileTpl><div class=ptile>
<div class=pvid><canvas></canvas>
<div class=ptop><span class=pachip hidden></span><span class=pstat></span></div>
<span class=pbadge hidden></span>
<div class=pover></div>
<div class=pmid>
<button class=pmb data-d=-1 title="Back 10 s (←)" aria-label="Back 10 seconds"><svg class=ic><use href="#i-skipb"/></svg><span class=pmn>10</span></button>
<button class=pmplay title="Pause (Space)" aria-label="Pause"><svg class=ic><use href="#i-pause"/></svg></button>
<button class=pmb data-d=1 title="Forward 10 s (→)" aria-label="Forward 10 seconds"><svg class=ic><use href="#i-skip"/></svg><span class=pmn>10</span></button>
</div>
<div class=pinfo><span class=pname><b class=pn></b><span class=pm></span></span><span class=pts hidden></span></div>
<div class=pctl>
<button class="icon sm paud" title="Listen to this camera (one camera at a time)" aria-label="Listen"><svg class=ic><use href="#i-mute"/></svg></button>
<button class="icon sm pfs" title="Enlarge this camera" aria-label="Enlarge this camera"><svg class=ic><use href="#i-expand"/></svg></button>
<button class="icon sm pstop" title="Close: stop this camera (frees playback capacity)" aria-label="Stop this camera"><svg class=ic><use href="#i-close"/></svg></button>
</div></div></div></template>

<script>
const KEY = new URLSearchParams(location.search).get('key') || '';
const q = KEY ? '?key=' + encodeURIComponent(KEY) : '';
const $ = (id) => document.getElementById(id);
$('navLive').href = '/' + q;
$('navSettings').href = '/settings' + q;
let CFG = null, cams = [], sel = new Set(), SID = null, ws = null, WS_OK = false, ST = null, RES = null;
let page = 0, loadedAt = 0, dragging = false, seekTarget = null, tileEls = {}, wsRetry = 0;
const p2 = (n) => String(n).padStart(2, '0');
const MON = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];

// ── NVR time (never the browser's zone) ───────────────────────────────────
function parts(ms){ const d = new Date(ms + CFG.tzOffsetMin * 60000);
  return {y: d.getUTCFullYear(), mo: d.getUTCMonth() + 1, d: d.getUTCDate(), h: d.getUTCHours(), mi: d.getUTCMinutes(), s: d.getUTCSeconds()}; }
function fTime(ms){ const p = parts(ms); return p2(p.h) + ':' + p2(p.mi) + ':' + p2(p.s); }
function fDate(ms){ const p = parts(ms); return p.y + '-' + p2(p.mo) + '-' + p2(p.d); }
function fLong(ms){ const p = parts(ms); return p.d + ' ' + MON[p.mo - 1] + ' ' + p.y; }
function fDay(ms){ const p = parts(ms); return p.d + ' ' + MON[p.mo - 1]; }
function multiDay(){ return RES && fDate(RES.fromMs) !== fDate(RES.toMs - 1); }              // range crosses midnight
function fStamp(ms){ return multiDay() ? fDay(ms) + ' ' + fTime(ms) : fTime(ms); }
function fSpan(h){ return h >= 48 && h % 24 === 0 ? (h / 24) + ' days' : h + ' hours'; }
function midnights(a, b){                                                                    // NVR-local 00:00 inside (a, b)
  const out = [], p = parts(a); let m = Date.UTC(p.y, p.mo - 1, p.d + 1) - CFG.tzOffsetMin * 60000;
  for (; m < b && out.length < 62; m += 86400000) out.push(m);
  return out;
}
function toMs(dateStr, timeStr){
  const d = (dateStr || '').split('-').map(Number), t = (timeStr || '').split(':').map(Number);
  if (d.length !== 3 || d.some(isNaN) || t.length < 2 || t.some(isNaN)) return NaN;
  return Date.UTC(d[0], d[1] - 1, d[2], t[0], t[1], t[2] || 0) - CFG.tzOffsetMin * 60000;
}
function nvrNowMs(){ return CFG.nvrNowMs + (Date.now() - loadedAt); }
function setRange(a, b){ $('fromD').value = fDate(a); $('fromT').value = fTime(a); $('toD').value = fDate(b); $('toT').value = fTime(b); }
function localStr(ms){ return fDate(ms) + 'T' + fTime(ms); }

// ── camera picker ─────────────────────────────────────────────────────────
function renderPicker(){
  const f = $('camSearch').value.trim().toLowerCase(), list = $('plist');
  list.textContent = '';
  cams.forEach(c => {
    const tech = c.nvr + ' · CH ' + c.channel;
    if (f && !(c.name.toLowerCase().includes(f) || tech.toLowerCase().includes(f))) return;
    const row = document.createElement('label'); row.className = 'opt';
    const cb = document.createElement('input'); cb.type = 'checkbox'; cb.checked = sel.has(c.index);
    cb.onchange = () => { cb.checked ? sel.add(c.index) : sel.delete(c.index); renderCount(); };
    const on = document.createElement('span'); on.className = 'on';
    const b = document.createElement('b'); b.textContent = c.name;
    const s = document.createElement('small'); s.textContent = tech;
    on.append(b, s); row.append(cb, on); list.append(row);
  });
}
function renderCount(){
  const n = sel.size;
  $('camCnt').textContent = n === 0 ? 'Select cameras' : n === cams.length ? 'All cameras (' + n + ')'
    : n === 1 ? cams.find(c => sel.has(c.index)).name : n + ' cameras';
  renderKept();
}

// ── how far back: each NVR's oldest recording (the server reads it from the NVRs) ──
function keptOf(n){ const r = (CFG.retention || {})[n]; return r && r.oldestMs ? r : null; }
function fKeptDays(r){ return r.days + ' day' + (r.days === 1 ? '' : 's'); }
function keptFor(){                                         // the selected cameras' NVRs (all of them if none)
  const nvrs = [...new Set((sel.size ? cams.filter(c => sel.has(c.index)) : cams).map(c => c.nvr))].sort();
  const rs = nvrs.map(keptOf);
  if (!nvrs.length || rs.some(r => !r)) return null;         // not known for all: the server decides
  return {oldestMs: Math.min(...rs.map(r => r.oldestMs)), text: nvrs.map((n, i) => n + ' keeps ' + fKeptDays(rs[i])
    + (i ? '' : ' of footage') + ' (from ' + fLong(rs[i].oldestMs) + ' ' + fTime(rs[i].oldestMs).slice(0, 5) + ')').join(', ')};
}
function renderKept(){
  if (!CFG) return;
  const all = Object.keys(CFG.retention || {}).sort().filter(n => keptOf(n));
  $('tzn').textContent = 'Times are NVR time (' + CFG.tz + ')'
    + (all.length ? ' · footage kept: ' + all.map(n => { const r = keptOf(n);
        return n + ' ' + fKeptDays(r) + ' (from ' + fDay(r.oldestMs) + ' ' + fTime(r.oldestMs).slice(0, 5) + ')'; }).join(', ') : '')
    + (CFG.remote ? ' · outside the office: recording gaps are found while playing' : '');
  const k = keptFor();
  $('fromD').min = $('toD').min = k ? fDate(k.oldestMs) : '';
}
async function refreshKept(){                               // the NVRs lose their oldest footage every hour
  try { const r = await fetch('/api/playback/config' + q); if (r.ok){ const c = await r.json(); CFG.retention = c.retention;
    if (c.smooth) CFG.smooth = c.smooth; renderKept(); } }
  catch (e) {}
}
$('camBtn').onclick = (e) => { e.stopPropagation(); const p = $('panel'); p.hidden = !p.hidden;
  $('camBtn').setAttribute('aria-expanded', String(!p.hidden)); if (!p.hidden){ renderPicker(); $('camSearch').focus(); } };
$('panel').onclick = (e) => e.stopPropagation();
document.addEventListener('click', () => { $('panel').hidden = true; $('camBtn').setAttribute('aria-expanded', 'false'); });
$('camSearch').oninput = renderPicker;
$('selAll').onclick = () => { cams.forEach(c => sel.add(c.index)); renderPicker(); renderCount(); };
$('selNone').onclick = () => { sel.clear(); renderPicker(); renderCount(); };
document.querySelectorAll('.presets button').forEach(b => b.onclick = () => {
  const now = nvrNowMs(), m = b.dataset.min;
  if (m === 'today'){ const p = parts(now); setRange(Date.UTC(p.y, p.mo - 1, p.d) - CFG.tzOffsetMin * 60000, now); }
  else setRange(now - (+m) * 60000, now);
});

// ── search ────────────────────────────────────────────────────────────────
function showErr(msg){ $('err').hidden = !msg; $('errTx').textContent = msg || ''; }
function validate(){
  const a = toMs($('fromD').value, $('fromT').value), b = toMs($('toD').value, $('toT').value);
  if (isNaN(a) || isNaN(b)) return 'Enter a valid From and To date and time.';
  if (b <= a) return 'To time must be after From time.';
  if (a >= nvrNowMs()) return 'From time is in the future.';
  if (!sel.size) return 'Select at least one camera.';
  const k = keptFor();                                      // From earlier than that: the server starts there
  if (k && b <= k.oldestMs) return 'No recordings that old: ' + k.text + '.';
  if (!k && b - a > CFG.maxRangeH * 3600000)
    return 'The time range is too long: at most ' + fSpan(CFG.maxRangeH) + " per search (the NVRs' oldest recordings are not known yet).";
  return '';
}
async function search(){
  if (!keptFor()) await refreshKept();                      // the server may know them by now
  const bad = validate(); showErr(bad); if (bad) return;
  const a = toMs($('fromD').value, $('fromT').value), b = toMs($('toD').value, $('toT').value);
  const order = cams.filter(c => sel.has(c.index)).map(c => c.index);          // display order
  if (sel.size > (CFG.limits.server || 4) && !confirm(sel.size + ' cameras selected. At most ' + CFG.limits.server
      + ' play at the same time; the rest wait on the next pages. Continue?')) return;
  closeWs();
  $('searchBtn').disabled = true; $('searchBtn').lastChild.textContent = 'Searching recordings…';
  $('empty').hidden = false; $('empty').innerHTML = '<span class=spinner></span><b>Searching recordings…</b>Asking the NVRs which footage exists.';
  try {
    const r = await fetch('/api/playback/search' + q, {method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({from: localStr(a), to: localStr(b), cameras: order, replaces: SID})});
    const d = await r.json().catch(() => ({}));
    if (d.retention){ CFG.retention = d.retention; renderKept(); }
    if (!r.ok || !d.ok){ showErr(d.error || ('Search failed (HTTP ' + r.status + ')')); $('empty').innerHTML = '<b>Recorded footage</b>Choose a time range and cameras, then Search recordings.'; return; }
    RES = d; SID = d.sid; page = 0; ST = null; seekTarget = null; AUD.tile = -1; AUD.muted = false;
    unfocus(true);
    if (d.note){ $('fromD').value = fDate(d.fromMs); $('fromT').value = fTime(d.fromMs); }   // started at the oldest recording
    renderResults(); openWs();
  } catch (e){ showErr('The server did not answer. Check the connection and try again.'); }
  finally { $('searchBtn').disabled = false; $('searchBtn').lastChild.textContent = 'Search recordings'; }
}
$('searchBtn').onclick = search;

function chipFor(t){
  const c = document.createElement('span'), st = t.availability;
  c.className = 'chip ' + (st === 'found' ? 'ok' : st === 'partial' ? 'part' : st === 'searching' ? '' : st === 'none' ? 'no' : 'bad');
  c.textContent = (st === 'found' ? '✓ ' : st === 'partial' ? '◐ ' : st === 'searching' ? '… ' : st === 'none' ? '– ' : '✕ ') + t.name
    + (st === 'partial' ? ' (gaps)' : st === 'none' ? ' — no recording' : st === 'unreachable' ? ' — NVR unreachable'
       : st === 'searching' ? ' — searching' : (st === 'found') ? '' : ' — unavailable');
  return c;
}
function renderResults(){
  $('summary').hidden = false; $('stage').hidden = false; $('empty').hidden = true; hideTip();
  $('recs').hidden = RES.tiles.length <= 1;                 // one camera: the seek bar shows its recordings
  $('sumNote').hidden = !RES.note; $('sumNote').textContent = RES.note || '';
  renderSummary(); renderSpeed(); buildTiles(); updateScrub(RES.fromMs); showTime(RES.fromMs);
}
function mergeSegs(list){                                    // the recorded parts of all cameras together
  const s = list.slice().sort((x, y) => x[0] - y[0]), out = [];
  s.forEach(([a, b]) => { const l = out[out.length - 1]; if (l && a <= l[1] + 1000) l[1] = Math.max(l[1], b); else out.push([a, b]); });
  return out;
}
function placeTicks(box, a, span, ends){                    // times along the axis; the days when the range crosses midnight
  box.textContent = '';
  const days = midnights(a, a + span), dayF = days.length <= 14 ? days.map(m => (m - a) / span) : [];
  dayF.forEach((f, i) => { const s = document.createElement('span'); s.className = 'tk dayk';
    s.style.left = (f * 100) + '%'; s.textContent = fDay(days[i]); box.append(s); });
  for (let k = ends ? 0 : 1; k <= (ends ? 6 : 5); k++){
    const f = k / 6; if (dayF.some(x => Math.abs(x - f) < 0.07)) continue;
    const s = document.createElement('span'); s.className = 'tk'; s.style.left = (f * 100) + '%';
    if (k === 0) s.style.transform = 'none'; if (k === 6) s.style.transform = 'translateX(-100%)';
    s.textContent = fStamp(a + span * f); box.append(s);
  }
}
function renderSummary(){                                   // again whenever search results arrive
  const d = RES, span = d.toMs - d.fromMs, days = midnights(d.fromMs, d.toMs);
  $('sumIv').textContent = fLong(d.fromMs) + ' · ' + fTime(d.fromMs) + ' – ' + (fDate(d.toMs) !== fDate(d.fromMs) ? fLong(d.toMs) + ' ' : '') + fTime(d.toMs) + ' ' + CFG.tz;
  const found = d.tiles.filter(t => t.availability === 'found' || t.availability === 'partial').length;
  const left = d.tiles.filter(t => t.availability === 'searching').length;
  $('sumCnt').textContent = d.tiles.length + ' camera' + (d.tiles.length === 1 ? '' : 's') + ' · recordings found for ' + found
    + (left ? ' · searching ' + left + ' more…' : '') + (span > 86400000 ? ' · ' + Math.round(span / 3600000) + ' h' : '');
  const chips = $('chips'); chips.textContent = ''; d.tiles.forEach(t => chips.append(chipFor(t)));
  const tl = $('tl'); tl.textContent = '';
  const dayLines = (el) => days.forEach(m => { const x = document.createElement('b'); x.className = 'day';
    x.style.left = ((m - d.fromMs) / span * 100) + '%'; el.append(x); });
  d.tiles.forEach(t => {
    if (t.availability === 'none' || t.availability === 'unreachable' || t.availability === 'error') return;
    const row = document.createElement('div'); row.className = 'tlrow'; row.dataset.tile = t.id;
    const n = document.createElement('span'); n.className = 'tn'; n.textContent = t.name;
    const bar = document.createElement('div'); bar.className = 'bar' + (t.segments ? '' : ' unk');
    if (t.availability === 'searching') bar.className = 'bar unk srch';
    bar.dataset.tile = t.id;                                // (the hover tip tells recorded / not)
    (t.segments || []).forEach(([s, e]) => { const i = document.createElement('i');
      i.style.left = ((s - d.fromMs) / span * 100) + '%'; i.style.width = Math.max(.3, (e - s) / span * 100) + '%';
      bar.append(i); });
    if (t.segments) dayLines(bar);
    row.append(n, bar); tl.append(row);
  });
  // the seek bar: what any camera recorded (stripes: none of them), the days
  const known = d.tiles.filter(t => t.segments), segs = $('ssegs'); segs.textContent = '';
  mergeSegs(known.flatMap(t => t.segments)).forEach(([s, e]) => { const i = document.createElement('i');
    i.style.left = ((s - d.fromMs) / span * 100) + '%'; i.style.width = Math.max(.25, (e - s) / span * 100) + '%'; segs.append(i); });
  $('strack').classList.toggle('unk', !known.length);
  $('strack').querySelectorAll('.day').forEach(x => x.remove()); dayLines($('strack'));
  placeTicks($('ticks'), d.fromMs, span, false); placeTicks($('tlTicks'), d.fromMs, span, true);
  $('tFrom').textContent = fStamp(d.fromMs); $('tTo').textContent = fStamp(d.toMs);
  markRows();
}
function markRows(){                                        // the camera being listened to / enlarged, in the list
  const fo = $('stage').dataset.fo;
  $('tl').querySelectorAll('.tlrow').forEach(r => r.classList.toggle('cur', r.dataset.tile === fo || +r.dataset.tile === AUD.tile));
}

// ── player grid ───────────────────────────────────────────────────────────
function pageTiles(){ const per = RES.tilesPerPage || 6; return RES.tiles.slice(page * per, page * per + per); }
function buildTiles(){
  const g = $('grid'); g.textContent = ''; tileEls = {};
  const list = pageTiles(), n = list.length;
  g.className = 'grid ' + (n <= 1 ? 'g1' : n === 2 ? 'g2' : n <= 4 ? 'g4' : 'g6');
  list.forEach(t => {
    const el = $('tileTpl').content.firstElementChild.cloneNode(true);
    el.querySelector('.pn').textContent = t.name;
    el.querySelector('.pm').textContent = t.nvr + ' · CH ' + t.channel;
    el.querySelector('.paud').onclick = () => toggleAudio(t.id);
    el.querySelector('.pfs').onclick = () => toggleFocus(t.id);
    el.querySelector('.pstop').onclick = () => send({op: 'stop', tile: t.id});
    if (n > 1) el.querySelector('.pvid').ondblclick = (ev) => { if (!ev.target.closest('button')) toggleFocus(t.id); };
    el.querySelector('.pfs').hidden = n <= 1;              // one camera is already the large player
    el.querySelectorAll('.pmb').forEach(b => b.onclick = (ev) => { skip(+b.dataset.d, ev.shiftKey); midShow(el); });
    el.querySelector('.pmplay').onclick = () => { $('playBtn').click(); midShow(el); };
    const pv = el.querySelector('.pvid');
    pv.addEventListener('pointermove', (ev) => { if (ev.pointerType === 'mouse') midShow(el); });
    pv.addEventListener('pointerdown', (ev) => { if (ev.pointerType !== 'mouse') midShow(el); });   // touch: a tap shows them
    pv.addEventListener('pointerleave', (ev) => { if (ev.pointerType === 'mouse') midHide(el); });
    el.dataset.id = t.id;
    g.append(el); tileEls[t.id] = {el, cv: el.querySelector('canvas'), over: el.querySelector('.pover'),
      stat: el.querySelector('.pstat'), ts: el.querySelector('.pts'), note: el.querySelector('.pachip'),
      badge: el.querySelector('.pbadge'), pending: null, busy: false};
    renderTile(t);
  });
  renderMid();
  const fo = $('stage').dataset.fo;
  if (fo != null && !tileEls[fo]) unfocus(); else renderFocus();
  const per = RES.tilesPerPage || 6, pages = Math.ceil(RES.tiles.length / per);
  $('pgnav').hidden = pages <= 1;
  $('pgTx').textContent = 'Cameras ' + (page * per + 1) + '–' + Math.min(RES.tiles.length, page * per + per) + ' of ' + RES.tiles.length;
}
// the centre controls of the large picture: shown while the mouse moves over it, hidden after 2.5 s still
let midTimer = 0;
function midOk(el){ const t = RES && RES.tiles[el.dataset.id];
  return !!t && ['PLAYING', 'PAUSED', 'SEEKING'].includes(t.state) && getComputedStyle(el.querySelector('.pmid')).display !== 'none'; }
function midShow(el){
  clearTimeout(midTimer);
  if (!midOk(el)){ midHide(el); return; }
  el.classList.add('mid'); el.classList.remove('midoff');
  midTimer = setTimeout(() => { if (el.querySelector('.pmid:hover')) midShow(el); else midHide(el, true); }, 2500);
}
function midHide(el, idle){ clearTimeout(midTimer); el.classList.remove('mid');
  el.classList.toggle('midoff', !!idle && !!document.fullscreenElement); }   // full screen: the cursor hides with them
function renderMid(){                                       // the play / pause icon follows the control bar's
  const p = !ST || ST.paused;
  Object.values(tileEls).forEach(e => { const b = e.el.querySelector('.pmplay');
    b.querySelector('use').setAttribute('href', p ? '#i-play' : '#i-pause');
    b.title = (p ? 'Play' : 'Pause') + ' (Space)'; b.setAttribute('aria-label', p ? 'Play' : 'Pause');
    if (e.el.classList.contains('mid') && !midOk(e.el)) midHide(e.el); });
}
$('pgPrev').onclick = () => turnPage(-1);
$('pgNext').onclick = () => turnPage(1);
function turnPage(d){
  const per = RES.tilesPerPage || 6, pages = Math.ceil(RES.tiles.length / per);
  page = (page + d + pages) % pages; buildTiles(); send({op: 'page', tiles: pageTiles().map(t => t.id)});
}
const LABEL = {SEARCHING: ['Searching…', ''], READY: ['Ready', 'ok'], OPENING: ['Opening…', 'warn'],
  SEEKING: ['Seeking…', 'warn'], PLAYING: ['Playing', 'ok'], PAUSED: ['Paused', ''], GAP: ['No recording here', 'info'],
  GAP_WAIT: ['Recording gap', 'info'], ENDED: ['Playback ended', ''], ERROR: ['Playback connection failed', 'bad'],
  NVR_UNREACHABLE: ['NVR unreachable', 'bad'], NO_RECORDING: ['No recording', ''], CAPACITY: ['Capacity reached', 'warn'],
  WAITING_SLOT: ['Waiting for NVR capacity', 'warn'], STOPPED: ['Stopped', ''], IDLE: ['Ready', ''], DENIED: ['Not permitted', 'bad']};
const SUB = {                                               // what it means -- a gap is the recording, not a fault
  GAP: 'This camera did not record at this moment. Jump to its nearest recording, or let the timeline run on.',
  GAP_WAIT: 'The other cameras play on; this one starts again by itself when its recording does.',
  NO_RECORDING: 'Nothing was recorded by this camera in the time range searched.',
  CAPACITY: 'Close another camera (✕ on its picture) to free a playback slot.',
  WAITING_SLOT: 'The NVR is busy with other streams; playback starts as soon as one is free.',
  ERROR: 'The NVR did not deliver this recording. Try again in a moment.',
  NVR_UNREACHABLE: 'The NVR does not answer on the network right now.'};
const WHY = {                                               // why a camera plays the fast scan at 2x / 4x
  busy: 'Smooth fast playback is in use by other cameras (the server decodes every frame for a limited number at once). Enlarge this camera to give it smooth playback.',
  remote: 'Outside the office network the NVRs send key frames only in fast playback.',
  behind: 'This server could not decode every frame fast enough, so this camera shows key frames only at this speed.',
  hidden: 'Not shown while another camera is enlarged.',
  off: 'Smooth fast playback is turned off on this server.'};
function renderTile(t){
  const e = tileEls[t.id]; if (!e) return;
  const [lab, cls] = LABEL[t.state] || [t.state, ''];
  e.stat.textContent = lab; e.stat.className = 'pstat ' + cls;
  const showOver = t.state !== 'PLAYING' && t.state !== 'PAUSED';
  e.over.hidden = !showOver;
  if (showOver){
    e.over.textContent = '';
    const kind = ['ERROR', 'NVR_UNREACHABLE', 'DENIED'].includes(t.state) ? 'bad' : ['CAPACITY', 'WAITING_SLOT'].includes(t.state) ? 'warn'
      : ['GAP', 'GAP_WAIT', 'NO_RECORDING', 'ENDED', 'STOPPED'].includes(t.state) ? 'info' : '';
    e.over.className = 'pover ' + kind;
    if (['OPENING', 'SEEKING', 'SEARCHING', 'WAITING_SLOT'].includes(t.state)){ const sp = document.createElement('span'); sp.className = 'spinner'; e.over.append(sp); }
    else e.over.append(icon(kind === 'bad' || kind === 'warn' ? 'i-alert' : t.state === 'ENDED' || t.state === 'STOPPED' ? 'i-history' : 'i-info'));
    const m = document.createElement('div'); m.textContent = t.msg || lab; e.over.append(m);
    if (SUB[t.state]){ const s = document.createElement('div'); s.className = 'sub'; s.textContent = SUB[t.state]; e.over.append(s); }
    const acts = document.createElement('div'); acts.className = 'acts';
    if (t.state === 'GAP' && t.gap){
      if (t.gap.prev) acts.append(btn('◀ Previous recording (' + fStamp(t.gap.prev - 2000) + ')', () => seek(t.gap.prev - 5000)));
      if (t.gap.next) acts.append(btn('Next recording (' + fStamp(t.gap.next) + ') ▶', () => seek(t.gap.next)));
    }
    if (['CAPACITY', 'ERROR', 'STOPPED', 'NVR_UNREACHABLE', 'ENDED'].includes(t.state) && ['found', 'partial'].includes(t.availability))
      acts.append(btn(t.state === 'ENDED' ? 'Play again from the start' : t.state === 'STOPPED' ? 'Play this camera again' : 'Try again', () => {
        if (t.state === 'ENDED') seek(RES.fromMs); else send({op: 'retry', tile: t.id}); }));
    if (acts.childNodes.length) e.over.append(acts);
  }
  // 2x / 4x: what this camera can show -- every frame (smooth) or key frames only (fast scan)
  const fast = ST && ST.speed !== 1, on = ['PLAYING', 'PAUSED', 'SEEKING'].includes(t.state);
  const sig = t.state + '|' + (fast ? t.fast + (ST.speed || '') : '');
  if (sig !== e.sig){ e.sig = sig; e.changed = performance.now(); }
  e.el.classList.toggle('notice', t.state !== 'PLAYING' || performance.now() - e.changed < 5000);
  if (fast && t.fast && on){
    e.badge.hidden = false; e.badge.className = 'pbadge ' + t.fast;
    e.badge.textContent = ST.speed + '× ' + (t.fast === 'smooth' ? 'smooth' : 'fast scan — reduced frame rate');
    e.badge.title = t.fast === 'smooth' ? 'Every frame is decoded and shown evenly (no sound above 1×).' : (WHY[t.fastWhy] || 'Key frames only (about 2 pictures a second).');
  } else e.badge.hidden = true;
  const mine = AUD.tile === t.id, pa = e.el.querySelector('.paud');
  const soundDenied = t.audioAllowed === false;             // not this viewer's to hear: no speaker at all
  const chip = e.note, playing = t.state === 'PLAYING' || t.state === 'PAUSED';
  chip.hidden = soundDenied || (!t.audio && !playing);
  chip.className = 'pachip' + (mine && !AUD.muted ? (fast ? ' warn' : ' on') : '');
  chip.textContent = '';
  chip.append(icon(t.audio && !(mine && AUD.muted) ? 'i-vol' : 'i-mute'),
    document.createTextNode(t.audio ? (mine ? (fast ? 'Audio at 1× only' : AUD.muted ? 'Audio muted' : 'Listening') : 'Audio') : 'No recorded audio'));
  chip.title = t.audio ? 'Recorded audio (' + t.audio + ')' + (fast ? ' — plays at 1× only' : '') : 'This camera recorded no sound';
  pa.hidden = soundDenied;
  pa.disabled = !t.audio;
  pa.title = !t.audio ? 'No recorded audio for this camera' : fast ? 'Listen to this camera (sound plays at 1× — fast playback has none)'
    : mine && !AUD.muted ? 'Stop listening' : 'Listen to this camera (one camera at a time)';
  e.el.querySelector('.pstop').disabled = !['PLAYING', 'PAUSED', 'OPENING', 'SEEKING', 'GAP', 'GAP_WAIT', 'WAITING_SLOT'].includes(t.state);
  const pic = ['PLAYING', 'PAUSED', 'SEEKING', 'ENDED', 'STOPPED'].includes(t.state);    // the time of the picture shown
  if (t.recMs && pic){ e.ts.hidden = false; e.ts.textContent = fTime(t.recMs) + ' ' + CFG.tz; } else if (!pic) e.ts.hidden = true;
}
function icon(id){ const s = document.createElementNS('http://www.w3.org/2000/svg', 'svg'); s.setAttribute('class', 'ic');
  const u = document.createElementNS('http://www.w3.org/2000/svg', 'use'); u.setAttribute('href', '#' + id); s.append(u); return s; }
function btn(text, fn){ const b = document.createElement('button'); b.className = 'sm'; b.textContent = text; b.onclick = fn; return b; }

// ── WebSocket: frames, audio, state ───────────────────────────────────────
function send(o){ if (ws && ws.readyState === 1) ws.send(JSON.stringify(o)); }
function closeWs(){ if (ws){ const w = ws; ws = null; try { w.close(); } catch (e) {} } audioStopAll(); }
function openWs(){
  const w = new WebSocket((location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/api/playback/ws?sid='
    + encodeURIComponent(SID) + (KEY ? '&key=' + encodeURIComponent(KEY) : ''));
  w.binaryType = 'arraybuffer'; ws = w;
  w.onopen = () => { WS_OK = true; wsRetry = 0; $('banner').hidden = true; send({op: 'page', tiles: pageTiles().map(t => t.id)});
    const fo = $('stage').dataset.fo; if (fo != null) send({op: 'focus', tile: +fo}); };
  w.onmessage = (ev) => {
    if (ws !== w) return;
    if (typeof ev.data === 'string'){ let m = {}; try { m = JSON.parse(ev.data); } catch (e) {}
      if (m.t === 'state') applyState(m);
      else if (m.t === 'avail') applyAvail(m);
      else if (m.t === 'error'){ banner(m.msg || 'Playback session ended.'); SID = null; }
      return; }
    const b = new Uint8Array(ev.data);
    if (b[0] === 86) onFrame(b); else if (b[0] === 65) onAudio(b);
  };
  w.onclose = () => {
    if (ws !== w || !SID) return;
    ws = null;
    banner('Connection to the server lost — reconnecting…');
    setTimeout(() => { if (!ws && SID) openWs(); }, Math.min(8000, 1500 * ++wsRetry));
  };
}
function banner(msg){ $('banner').hidden = !msg; $('bannerTx').textContent = msg || ''; }
function u64(b, o){ const v = new DataView(b.buffer, b.byteOffset); return v.getUint32(o) * 4294967296 + v.getUint32(o + 4); }
function onFrame(b){
  const id = b[1], ms = u64(b, 2), e = tileEls[id]; if (!e) return;
  e.pending = {blob: new Blob([b.subarray(14)], {type: 'image/jpeg'}), ms};
  if (!e.busy) drawNext(e);
}
function drawNext(e){
  const p = e.pending; if (!p){ e.busy = false; return; }
  e.pending = null; e.busy = true;
  createImageBitmap(p.blob).then(bm => {
    if (e.cv.width !== bm.width || e.cv.height !== bm.height){ e.cv.width = bm.width; e.cv.height = bm.height; }
    e.cv.getContext('2d').drawImage(bm, 0, 0); bm.close();
    e.ts.hidden = false; e.ts.textContent = fTime(p.ms) + ' ' + CFG.tz;
  }).catch(() => {}).finally(() => drawNext(e));
}
function showTime(ms){                                      // the big clock under the video
  $('nowT').textContent = fTime(ms);
  $('nowD').textContent = fLong(ms) + ' · ' + CFG.tz + (ST && ST.speed !== 1 ? ' · ' + ST.speed + '×' : '');
}
function applyState(m){
  ST = m; m.at = performance.now();
  (m.tiles || []).forEach(t => { const r = RES.tiles[t.id]; if (r) Object.assign(r, t); renderTile(t); });
  const pb = $('playBtn');
  pb.querySelector('use').setAttribute('href', m.paused ? '#i-play' : '#i-pause');
  $('playTx').textContent = m.paused ? 'Play' : 'Pause'; pb.setAttribute('aria-label', m.paused ? 'Play' : 'Pause');
  pb.title = (m.paused ? 'Play' : 'Pause') + ' (Space)';
  const shown = seekTarget != null ? seekTarget : m.posMs;
  if (seekTarget != null && Math.abs(m.posMs - seekTarget) < 4000) seekTarget = null;
  showTime(shown);
  if (!dragging) updateScrub(shown);
  renderSpeed(); renderAudio(); renderMid();
  document.title = (m.paused ? '❚❚ ' : '▶ ') + 'Playback · GRAV CCTV';
  (m.notes || []).forEach(n => { if (!seenNotes.has(n.t + n.text)){ seenNotes.add(n.t + n.text); toast(RES.tiles[n.tile].name + ': ' + n.text); } });
}
const seenNotes = new Set();
setInterval(() => {                                         // the clock and the seek bar move on between state messages
  if (!ST || !RES || ST.paused || dragging || seekTarget != null || !pageTiles().some(t => t.state === 'PLAYING')) return;
  const ms = Math.min(RES.toMs, ST.posMs + Math.min(1500, performance.now() - ST.at) * ST.speed);   // (at most 1.5 s ahead)
  showTime(ms); updateScrub(ms);
}, 200);
function applyAvail(m){                                     // recording searches that finished
  (m.tiles || []).forEach(t => { const r = RES.tiles[t.id]; if (r) Object.assign(r, t); });
  renderSummary(); (m.tiles || []).forEach(t => renderTile(RES.tiles[t.id])); renderAudio();
  $('recs').hidden = RES.tiles.length <= 1;
}
function toast(text){ const t = document.createElement('div'); t.className = 'toast'; t.append(icon('i-info'));
  const s = document.createElement('span'); s.className = 'tx'; s.textContent = text; t.append(s);
  t.onclick = () => t.remove(); document.body.append(t); setTimeout(() => t.remove(), 4000); }

// ── transport: play / pause / speed / seek ────────────────────────────────
$('playBtn').onclick = () => { if (!ST) return; send({op: ST.paused ? 'play' : 'pause'}); };
function skip(dir, big){ if (!ST) return; seek((seekTarget != null ? seekTarget : ST.posMs) + dir * (big ? 600000 : 10000)); }
$('backBtn').onclick = (ev) => skip(-1, ev.shiftKey);
$('fwdBtn').onclick = (ev) => skip(1, ev.shiftKey);
function renderSpeed(){
  const seg = $('speedSeg'); if (!seg.childNodes.length) (CFG.speeds || [1, 2, 4]).forEach(x => {
    const b = document.createElement('button'); b.type = 'button'; b.textContent = x + '×'; b.dataset.x = x;
    b.title = x === 1 ? 'Normal speed (with sound)' : x + '× — smooth (every frame) on the office network, else fast scan '
      + '(key frames only, reduced frame rate). No sound above 1×.';
    b.onclick = () => send({op: 'speed', x}); seg.append(b); });
  const cur = ST ? ST.speed : 1;
  seg.querySelectorAll('button').forEach(b => b.setAttribute('aria-pressed', String(+b.dataset.x === cur)));
  const note = $('speedNote');
  if (cur === 1 || !RES){ note.hidden = true; return; }
  const on = pageTiles().filter(t => ['PLAYING', 'PAUSED', 'SEEKING'].includes(t.state) && t.fast);
  const sm = on.filter(t => t.fast === 'smooth').length, sc = on.length - sm;
  note.hidden = false; note.className = 'mode ' + (sc ? 'scan' : 'smooth');
  note.textContent = !on.length ? cur + '× · no sound above 1×' : !sc ? 'Smooth · every frame · no sound'
    : !sm ? 'Fast scan — reduced frame rate · no sound' : sm + ' smooth · ' + sc + ' fast scan — reduced frame rate';
  note.title = !sc ? 'Every recorded frame is decoded; the picture moves evenly.'
    : 'Fast scan: the NVR sends key frames only (about one per 2 s of footage). ' + (WHY[(on.find(t => t.fast === 'scan') || {}).fastWhy] || '');
}
function seek(ms){ if (!RES) return; ms = Math.max(RES.fromMs, Math.min(RES.toMs - 1000, ms)); seekTarget = ms; updateScrub(ms);
  showTime(ms); send({op: 'seek', ms}); }
function updateScrub(ms){
  if (!RES) return; const f = Math.max(0, Math.min(1, (ms - RES.fromMs) / (RES.toMs - RES.fromMs)));
  $('sfill').style.width = (f * 100) + '%'; $('sknob').style.left = (f * 100) + '%';
  $('strack').setAttribute('aria-valuetext', fStamp(ms));
  const bars = $('recs').hidden ? [] : $('tl').querySelectorAll('.bar'), hd = $('tlHead');   // the playhead through every camera
  hd.hidden = !bars.length; if (!bars.length) return;
  const box = $('recs').getBoundingClientRect(), a = bars[0].getBoundingClientRect(), z = bars[bars.length - 1].getBoundingClientRect();
  hd.style.left = (a.left - box.left + f * a.width) + 'px'; hd.style.top = (a.top - box.top - 3) + 'px'; hd.style.height = (z.bottom - a.top + 6) + 'px';
}
function msAt(ev, el){ const r = (el || $('strack')).getBoundingClientRect(); const f = Math.max(0, Math.min(1, (ev.clientX - r.left) / r.width));
  return RES.fromMs + f * (RES.toMs - RES.fromMs); }
$('strack').addEventListener('pointerdown', (ev) => { if (!RES) return; dragging = true; $('strack').setPointerCapture(ev.pointerId); scrubTo(ev); });
$('strack').addEventListener('pointermove', (ev) => { if (dragging) scrubTo(ev); else showTip($('strack'), ev.clientX); });
$('strack').addEventListener('pointerup', (ev) => { if (!dragging) return; dragging = false; seek(msAt(ev));
  if (ev.pointerType !== 'mouse') hideTip(); });
$('strack').addEventListener('pointercancel', () => { dragging = false; hideTip(); });
$('strack').addEventListener('pointerleave', () => { if (!dragging) hideTip(); });
$('strack').addEventListener('keydown', (ev) => { if (!ST) return;            // Shift: 10 minutes
  const step = ev.shiftKey ? 600000 : 10000;
  if (ev.key === 'ArrowRight'){ seek((seekTarget || ST.posMs) + step); ev.preventDefault(); }
  if (ev.key === 'ArrowLeft'){ seek((seekTarget || ST.posMs) - step); ev.preventDefault(); } });
function scrubTo(ev){ const ms = msAt(ev); updateScrub(ms); showTime(ms); showTip($('strack'), ev.clientX); }   // no seek until release

// ── hover: the date and time under the mouse, on the seek bar and on every camera's bar ──
let tipTimer = null;
function showTip(el, clientX){                             // el: the seek bar or a camera bar (the same time axis)
  if (!RES) return;
  const r = el.getBoundingClientRect();
  if (!r.width) return;
  const f = Math.max(0, Math.min(1, (clientX - r.left) / r.width)), ms = RES.fromMs + f * (RES.toMs - RES.fromMs);
  const t = el.dataset.tile ? RES.tiles.find(x => String(x.id) === el.dataset.tile) : null;
  const known = RES.tiles.filter(x => x.segments), inSeg = (x) => x.segments.some(([s, e]) => s <= ms && ms < e);
  $('tlTipT').textContent = fLong(ms) + ' · ' + fTime(ms);
  $('tlTipS').hidden = t ? !(t.segments && !inSeg(t)) : !(known.length && !known.some(inSeg));   // a gap there
  const tip = $('tlTip'); tip.hidden = false;
  const x = r.left + f * r.width, half = tip.offsetWidth / 2, vw = document.documentElement.clientWidth;
  tip.style.left = Math.max(half + 4, Math.min(vw - half - 4, x)) + 'px';
  tip.style.top = (r.top - 6) + 'px';
  const bars = el.closest('#tl') ? [...$('tl').querySelectorAll('.bar')] : [el];     // a guide line through every camera
  const ln = $('tlLine'); ln.hidden = false;
  const top = bars[0].getBoundingClientRect().top, bottom = bars[bars.length - 1].getBoundingClientRect().bottom;
  ln.style.left = x + 'px'; ln.style.top = top + 'px'; ln.style.height = (bottom - top) + 'px';
}
function hideTip(){ clearTimeout(tipTimer); $('tlTip').hidden = true; $('tlLine').hidden = true; }
window.addEventListener('scroll', hideTip, {passive: true});
window.addEventListener('resize', () => { if (ST) updateScrub(seekTarget != null ? seekTarget : ST.posMs); });
$('tl').addEventListener('pointermove', (ev) => { const bar = ev.target.closest('.bar'); if (bar) showTip(bar, ev.clientX); else hideTip(); });
$('tl').addEventListener('pointerleave', (ev) => { if (ev.pointerType === 'mouse') hideTip(); });
$('tl').addEventListener('pointerdown', (ev) => { const bar = ev.target.closest('.bar');      // touch: shown for a moment
  if (bar && ev.pointerType !== 'mouse'){ showTip(bar, ev.clientX); clearTimeout(tipTimer); tipTimer = setTimeout(hideTip, 2500); } });
$('tl').addEventListener('click', (ev) => { const bar = ev.target.closest('.bar'); if (bar && RES) seek(msAt(ev, bar)); });
document.addEventListener('keydown', (ev) => {
  if (ev.target.tagName === 'INPUT' || ev.ctrlKey || ev.metaKey || ev.altKey) return;
  if (ev.key === ' ' && ST){ ev.preventDefault(); send({op: ST.paused ? 'play' : 'pause'}); return; }
  if (!RES || ev.target === $('strack')) return;            // (the seek bar has its own arrow keys)
  if (ev.key === 'ArrowRight' || ev.key === 'ArrowLeft'){ ev.preventDefault(); skip(ev.key === 'ArrowRight' ? 1 : -1, ev.shiftKey); }
  else if (ev.key === 'f' || ev.key === 'F') toggleFullscreen();
  else if (ev.key === 'Escape' && $('stage').classList.contains('focus') && !document.fullscreenElement) unfocus();
});

// ── one camera large (enlarge) and full screen ────────────────────────────
function toggleFocus(id){
  const st = $('stage');
  if (st.classList.contains('focus') && st.dataset.fo == id){ unfocus(); return; }
  st.classList.add('focus'); st.dataset.fo = id;
  send({op: 'focus', tile: id}); renderFocus();
}
function unfocus(quiet){ const st = $('stage'); const was = st.classList.contains('focus');
  st.classList.remove('focus'); delete st.dataset.fo;
  if (was && !quiet) send({op: 'focus', tile: -1}); renderFocus(); }
function renderFocus(){
  const fo = $('stage').dataset.fo;
  Object.values(tileEls).forEach(e => { const on = e.el.dataset.id === fo; e.el.classList.toggle('fo', on);
    const b = e.el.querySelector('.pfs'); b.querySelector('use').setAttribute('href', on ? '#i-min' : '#i-expand');
    b.title = on ? 'Back to all cameras (Esc)' : 'Enlarge this camera (or double-click the picture)'; b.setAttribute('aria-label', b.title); });
  markRows();
}
function toggleFullscreen(){ const st = $('stage');
  if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
  else if (st.requestFullscreen) st.requestFullscreen().catch(() => {}); }
$('fsBtn').onclick = toggleFullscreen;
document.addEventListener('fullscreenchange', () => { const on = !!document.fullscreenElement;
  $('fsBtn').querySelector('use').setAttribute('href', on ? '#i-min' : '#i-max');
  $('fsBtn').title = on ? 'Exit full screen (F / Esc)' : 'Full screen (F)'; $('fsBtn').setAttribute('aria-label', $('fsBtn').title); hideTip(); });

// ── audio: one camera at a time, off until the speaker is clicked (browser autoplay
// rules). Recorded sound plays at 1× only: in fast playback there is none (fast scan:
// the NVRs send no audio at all; smooth: the sound would be 4x too fast) -- the
// choice is kept and the sound comes back by itself at 1×. Many CCTV microphones
// record very quietly (NVR1: typically -50 to -58 dBFS), so quiet sound is raised
// automatically (up to +30 dB towards -24 dBFS) with a limiter in front of the volume.
const AUD = {tile: -1, muted: false, ctx: null, boost: null, comp: null, gain: null, meter: null, mbuf: null,
  next: 0, srcs: [], volume: 50, up: 1, lastPkt: 0, packets: 0, lv: [], inDb: -120, boostDb: 0, outDb: -120};
try { const v = parseInt(localStorage.getItem('cctv-volume'), 10); if (v >= 0 && v <= 100) AUD.volume = v; } catch (e) {}
$('vol').value = String(AUD.volume);
$('vol').oninput = (e) => { AUD.volume = +e.target.value; try { localStorage.setItem('cctv-volume', String(AUD.volume)); } catch (err) {} applyGain(); };
const ULAW = new Float32Array(256), ALAW = new Float32Array(256);
for (let i = 0; i < 256; i++){
  const u = ~i & 0xFF, s = ((((u & 0x0F) << 3) + 0x84) << ((u >> 4) & 7)) - 0x84;
  ULAW[i] = ((u & 0x80) ? -s : s) / 32768;
  const a = i ^ 0x55, e = (a >> 4) & 7, m = a & 0x0F, t = e ? (((m << 4) + 0x108) << (e - 1)) : ((m << 4) + 8);
  ALAW[i] = ((a & 0x80) ? t : -t) / 32768;
}
function audioCtx(){
  if (!AUD.ctx){ const C = window.AudioContext || window.webkitAudioContext, ctx = AUD.ctx = new C();
    AUD.boost = ctx.createGain(); AUD.comp = ctx.createDynamicsCompressor(); AUD.gain = ctx.createGain();
    AUD.meter = ctx.createAnalyser(); AUD.meter.fftSize = 2048; AUD.mbuf = new Float32Array(AUD.meter.fftSize);
    const c = AUD.comp;                  // limiter: a loud event right after a quiet (raised) stretch
    c.threshold.value = -6; c.knee.value = 4; c.ratio.value = 20; c.attack.value = 0.003; c.release.value = 0.25;
    AUD.boost.connect(c); c.connect(AUD.gain); AUD.gain.connect(AUD.meter); AUD.meter.connect(ctx.destination);
    try { ctx.createBuffer(1, 8, 8000); AUD.up = 1; } catch (e) { AUD.up = 3; } }
  if (AUD.ctx.state !== 'running') AUD.ctx.resume().catch(() => {});
  return AUD.ctx;
}
function applyGain(){ if (AUD.gain) AUD.gain.gain.setTargetAtTime(AUD.volume / 50, AUD.ctx.currentTime, 0.01); }
function flushAudio(){ AUD.srcs.forEach(x => { try { x.stop(); } catch (e) {} }); AUD.srcs = []; AUD.next = 0; }
function resetLevels(){ AUD.lv = []; AUD.boostDb = 0; AUD.inDb = -120; AUD.outDb = -120; AUD.lastPkt = 0;
  if (AUD.boost) AUD.boost.gain.value = 1; }
function audioStopAll(){ AUD.tile = -1; AUD.muted = false; flushAudio(); resetLevels(); }
function wantedAudio(){ return AUD.tile >= 0 && !AUD.muted ? AUD.tile : -1; }
function audioChanged(){ flushAudio(); resetLevels(); send({op: 'audio', tile: wantedAudio()}); renderAudio();
  if (RES) pageTiles().forEach(t => renderTile(t)); markRows(); }
function toggleAudio(id){                                   // a tile's speaker: listen to THIS camera
  audioCtx(); applyGain();                                  // inside the click: the browser allows sound
  if (AUD.tile === id && !AUD.muted) AUD.tile = -1; else { AUD.tile = id; AUD.muted = false; }
  audioChanged();
}
function defaultAudioTile(){                                // the transport speaker with no camera chosen
  const vis = pageTiles(), fo = $('stage').dataset.fo, pool = fo != null ? vis.filter(t => String(t.id) === fo) : vis;
  const t = pool.find(t => t.audio && t.state === 'PLAYING') || pool.find(t => t.audio) || vis.find(t => t.audio);
  return t ? t.id : -1;
}
$('audBtn').onclick = () => {                               // the transport speaker: listen / mute / unmute
  audioCtx(); applyGain();
  if (AUD.tile < 0){ const id = defaultAudioTile(); if (id < 0) return; AUD.tile = id; AUD.muted = false; }
  else AUD.muted = !AUD.muted;
  audioChanged();
};
function measureOut(){                                      // what reaches the speakers (after boost + volume)
  if (!AUD.meter) return;
  AUD.meter.getFloatTimeDomainData(AUD.mbuf); let s = 0; for (let i = 0; i < AUD.mbuf.length; i++) s += AUD.mbuf[i] * AUD.mbuf[i];
  const db = 10 * Math.log10(s / AUD.mbuf.length + 1e-12); AUD.outDb = Math.max(db, AUD.outDb - 6);    // fast up, slow down
}
function renderAudio(){
  const box = $('abox'); if (!RES){ box.hidden = true; return; }
  // only cameras whose sound this viewer may hear take part (per-person CCTV permissions)
  const vis = pageTiles().filter(t => t.audioAllowed !== false), sel = AUD.tile >= 0 ? RES.tiles[AUD.tile] : null, tx = $('audTx'), btn = $('audBtn');
  if (!vis.length && !sel){ box.hidden = true; return; }
  let msg, warn = false, on = false;
  if (sel){
    const nm = sel.name;
    if (AUD.muted) msg = 'Muted · ' + nm;
    else if (ST && ST.speed !== 1){ msg = 'Audio plays at 1× only (no sound in fast playback) · ' + nm; warn = on = true; }
    else if (ST && ST.paused){ msg = 'Paused · ' + nm; on = true; }
    else if (!sel.audio){ on = true; msg = sel.state === 'PLAYING' ? 'No recorded audio · ' + nm : 'Audio · ' + nm + ' · waiting for the camera…'; }
    else if (AUD.ctx && AUD.ctx.state !== 'running'){ msg = 'Click the speaker to allow sound'; warn = true; }
    else if (performance.now() - AUD.lastPkt > 1500){ msg = 'Waiting for audio… · ' + nm; on = true; }
    else { on = true; msg = 'Playing · ' + nm + ' · ' + (AUD.outDb > -80 ? Math.round(AUD.outDb) + ' dB' : 'no sound')
      + (AUD.boostDb >= 3 ? ' · quiet microphone raised +' + Math.round(AUD.boostDb) + ' dB' : ''); }
  } else if (vis.some(t => t.audio)) msg = ST && ST.speed !== 1 ? 'Audio available at 1× playback' : 'Audio available — click the speaker to listen';
  else if (vis.some(t => t.state === 'PLAYING' || t.state === 'PAUSED')) msg = 'No recorded audio for these cameras';
  else msg = 'Audio: waiting for the cameras…';
  box.hidden = false; tx.textContent = msg; tx.classList.toggle('warn', warn); tx.title = msg;
  const live = on && !AUD.muted;
  btn.classList.toggle('on', live); btn.querySelector('use').setAttribute('href', live ? '#i-vol' : '#i-mute');
  btn.title = AUD.tile < 0 ? 'Listen' : AUD.muted ? 'Unmute' : 'Mute'; btn.setAttribute('aria-label', btn.title);
  btn.disabled = AUD.tile < 0 && !vis.some(t => t.audio);
  Object.values(tileEls).forEach(e => { const mine = +e.el.dataset.id === AUD.tile && !AUD.muted;
    e.el.classList.toggle('aud', mine); const b = e.el.querySelector('.paud'); b.classList.toggle('on', mine);
    b.querySelector('use').setAttribute('href', mine ? '#i-vol' : '#i-mute'); });
  if (ST && ST.audioTile !== undefined && ST.audioTile !== wantedAudio()) send({op: 'audio', tile: wantedAudio()});
}
setInterval(() => { if (RES && AUD.tile >= 0){ measureOut(); renderAudio(); } }, 400);
function onAudio(b){
  if (b[1] !== AUD.tile || AUD.muted || !AUD.ctx || (ST && (ST.paused || ST.speed !== 1))) return;
  const ctx = AUD.ctx, tab = b[2] === 8 ? ALAW : ULAW, n = b.length - 15, up = AUD.up;
  if (n <= 0) return;
  const buf = ctx.createBuffer(1, n * up, 8000 * up), ch = buf.getChannelData(0);
  let sq = 0;
  for (let k = 0; k < n; k++){ const v = tab[b[15 + k]]; sq += v * v; for (let r = 0; r < up; r++) ch[k * up + r] = v; }
  const t = performance.now(); AUD.lastPkt = t; AUD.packets++;
  AUD.lv.push([t, 10 * Math.log10(sq / n + 1e-12)]); while (AUD.lv.length && t - AUD.lv[0][0] > 3000) AUD.lv.shift();
  const lv = AUD.lv.map(x => x[1]).sort((x, y) => x - y); AUD.inDb = lv[Math.floor(lv.length * 0.8)];
  const boost = Math.max(0, Math.min(30, -24 - AUD.inDb));
  if (Math.abs(boost - AUD.boostDb) >= 1){ AUD.boostDb = boost; AUD.boost.gain.setTargetAtTime(Math.pow(10, boost / 20), ctx.currentTime, 0.5); }
  const now = ctx.currentTime;
  if (AUD.next < now + 0.02) AUD.next = now + 0.3;
  else if (AUD.next > now + 1.0){ flushAudio(); AUD.next = now + 0.3; }
  const ahead = AUD.next - now, rate = ahead > 0.55 ? 1.02 : ahead < 0.2 ? 0.98 : 1;
  const src = ctx.createBufferSource(); src.buffer = buf; src.playbackRate.value = rate; src.connect(AUD.boost);
  src.start(AUD.next); AUD.srcs.push(src);
  src.onended = () => { const k = AUD.srcs.indexOf(src); if (k >= 0) AUD.srcs.splice(k, 1); };
  AUD.next += n / 8000 / rate;
}
window.cctvAudioStats = () => ({context: AUD.ctx ? AUD.ctx.state : null, tile: AUD.tile, muted: AUD.muted, volume: AUD.volume,
  packets: AUD.packets, lastPacketAgoMs: AUD.lastPkt ? Math.round(performance.now() - AUD.lastPkt) : null,
  inputDb: Math.round(AUD.inDb), boostDb: Math.round(AUD.boostDb), outputDb: Math.round(AUD.outDb), queued: AUD.srcs.length,
  status: $('audTx').textContent});

// ── leaving: stop the playback on the server at once (it would also stop after a grace period) ──
window.addEventListener('pagehide', () => {
  if (SID && navigator.sendBeacon) navigator.sendBeacon('/api/playback/close' + q, new Blob([JSON.stringify({sid: SID})], {type: 'application/json'}));
});

// ── start ─────────────────────────────────────────────────────────────────
fetch('/api/playback/config' + q).then(r => { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); }).then(c => {
  CFG = c; loadedAt = Date.now(); cams = c.cameras;
  // Who is looking: the camera list above is already only what they may play back.
  const v = c.viewer || {};
  $('navSettings').hidden = !v.admin;
  $('navLive').hidden = !v.admin && !v.live;
  $('who').hidden = !v.signOut; $('whoName').textContent = v.name || v.email || ''; $('whoName').title = v.email || '';
  if (!cams.length){
    $('empty').innerHTML = '<b>No recorded playback assigned</b>No cameras with recorded playback have been assigned to your account.';
    $('searchBtn').disabled = true;
  }
  const now = nvrNowMs(); setRange(now - 3600000, now);
  renderCount();                                            // (+ the footage-kept hint)
  if (!keptFor()) setTimeout(refreshKept, 20000);           // checked right after a server start
  setInterval(refreshKept, 10 * 60000);
}).catch(e => showErr('Could not load the playback settings (' + e.message + ').'));
</script>
</body>
</html>
""")
