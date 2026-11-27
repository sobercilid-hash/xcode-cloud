from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, StreamingResponse, JSONResponse, Response, RedirectResponse
from pydantic import BaseModel
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote
from requests.adapters import HTTPAdapter
import threading
import requests
import yt_dlp
import urllib3.util.connection as urllib3_cn
import socket
import json
import time
import re

urllib3_cn.allowed_gai_family = lambda: socket.AF_INET

app = FastAPI()

search_session = requests.Session()
search_session.headers.update({
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept-Language": "ar,en;q=0.9",
})
search_session.cookies.update({
    "CONSENT": "YES+cb.20210328-17-p0.en+FX+417",
    "SOCS": "CAESEwgDEgk0ODE3Nzk3MjQaAmFyIAEaBgiA_LyaBg",
})

cdn_session = requests.Session()
adapter = HTTPAdapter(pool_connections=40, pool_maxsize=40, max_retries=1)
search_session.mount("https://", adapter)
cdn_session.mount("https://", adapter)
cdn_session.mount("http://", adapter)

SEARCH_CACHE = {}
FAST_URL_CACHE = {}
STREAM_META_CACHE = {}
LYRICS_CACHE = {}
URL_IN_PROGRESS = {}
LOCK = threading.Lock()
executor = ThreadPoolExecutor(max_workers=6)

class PrefetchRequest(BaseModel):
    ids: list[str]
    quality: str = "high"

SW_JS = r"""
const CACHE_NAME = 'xcode-shell-v7';

self.addEventListener('install', (event) => {
    event.waitUntil(
        caches.open(CACHE_NAME).then((cache) => cache.addAll(['/', '/manifest.json']))
    );
    self.skipWaiting();
});

self.addEventListener('activate', (event) => {
    event.waitUntil(
        caches.keys().then((keys) =>
            Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)))
        ).then(() => self.clients.claim())
    );
});

self.addEventListener('fetch', (event) => {
    if (event.request.method !== 'GET') return;
    const url = new URL(event.request.url);
    if (url.origin === location.origin) {
        event.respondWith(
            fetch(event.request)
                .then((res) => {
                    if (res.ok && (url.pathname === '/' || url.pathname === '/manifest.json')) {
                        const clone = res.clone();
                        caches.open(CACHE_NAME).then((cache) => cache.put(url.pathname, clone));
                    }
                    return res;
                })
                .catch(() => caches.match(url.pathname).then((r) => r || caches.match('/')))
        );
    }
});
"""

HTML_PAGE = r"""
<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
    <meta name="apple-mobile-web-app-capable" content="yes">
    <meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
    <meta name="apple-mobile-web-app-title" content="xcode">
    <link rel="manifest" href="/manifest.json">
    <title>xcode — مشغل الموسيقى</title>
    <link rel="preconnect" href="https://fonts.googleapis.com">
    <link href="https://fonts.googleapis.com/css2?family=Cairo:wght@400;600;700;800&display=swap" rel="stylesheet">
    <style>
        :root {
            --bg-base: #09090b;
            --bg-panel: #111114;
            --bg-card: rgba(255, 255, 255, 0.04);
            --bg-card-hover: rgba(255, 255, 255, 0.08);
            --accent: #1ed760;
            --accent-hover: #1fdf64;
            --accent-glow: rgba(30, 215, 96, 0.25);
            --text-main: #ffffff;
            --text-sub: #a1a1aa;
            --border: rgba(255, 255, 255, 0.08);
        }

        * { box-sizing: border-box; margin: 0; padding: 0; -webkit-tap-highlight-color: transparent; }
        body {
            font-family: 'Cairo', system-ui, -apple-system, sans-serif;
            background: var(--bg-base);
            color: var(--text-main);
            height: 100vh;
            height: 100dvh;
            display: flex;
            flex-direction: column;
            overflow: hidden;
            user-select: none;
        }

        ::-webkit-scrollbar { width: 6px; }
        ::-webkit-scrollbar-track { background: transparent; }
        ::-webkit-scrollbar-thumb { background: rgba(255,255,255,0.15); border-radius: 10px; }
        ::-webkit-scrollbar-thumb:hover { background: rgba(255,255,255,0.3); }

        .layout {
            display: flex;
            flex: 1;
            overflow: hidden;
            gap: 10px;
            padding: 10px 10px 0 10px;
        }

        .sidebar {
            width: 270px;
            background: var(--bg-panel);
            border: 1px solid var(--border);
            border-radius: 16px;
            padding: 20px 16px;
            display: flex;
            flex-direction: column;
            gap: 12px;
        }

        .brand {
            display: flex;
            align-items: center;
            gap: 12px;
            padding: 0 6px 6px 6px;
        }
        .brand-icon {
            width: 38px;
            height: 38px;
            border-radius: 10px;
            background: linear-gradient(135deg, #1ed760, #0d9488);
            display: flex;
            align-items: center;
            justify-content: center;
            color: #000;
            box-shadow: 0 4px 15px var(--accent-glow);
        }
        .brand-name {
            font-size: 22px;
            font-weight: 800;
            letter-spacing: 0.5px;
            background: linear-gradient(90deg, #fff, #a1a1aa);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
            text-transform: lowercase;
        }
        .brand-tag {
            font-size: 10px;
            background: rgba(30, 215, 96, 0.15);
            color: var(--accent);
            padding: 2px 7px;
            border-radius: 6px;
            font-weight: 700;
        }

        .nav-btn {
            display: flex;
            align-items: center;
            justify-content: space-between;
            background: transparent;
            border: 1px solid transparent;
            color: var(--text-sub);
            font-family: inherit;
            font-size: 14px;
            font-weight: 700;
            padding: 11px 14px;
            border-radius: 12px;
            cursor: pointer;
            transition: all 0.2s ease;
        }
        .nav-btn-left { display: flex; align-items: center; gap: 12px; }
        .nav-btn:hover { background: var(--bg-card); color: #fff; }
        .nav-btn.active {
            background: var(--bg-card-hover);
            border-color: var(--border);
            color: #fff;
        }
        .nav-btn.active svg { color: var(--accent); }
        .nav-badge {
            font-size: 11px;
            background: rgba(30, 215, 96, 0.15);
            color: var(--accent);
            padding: 1px 8px;
            border-radius: 10px;
            font-weight: 800;
        }

        .pl-header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            color: var(--text-sub);
            font-size: 12px;
            font-weight: 700;
            border-top: 1px solid var(--border);
            padding: 14px 6px 0 6px;
            margin-top: 4px;
        }
        .add-pl-btn {
            background: var(--bg-card);
            border: 1px solid var(--border);
            color: #fff;
            width: 28px;
            height: 28px;
            border-radius: 8px;
            cursor: pointer;
            display: flex;
            align-items: center;
            justify-content: center;
            transition: 0.2s;
        }
        .add-pl-btn:hover { background: var(--accent); color: #000; border-color: var(--accent); }

        .playlist-list {
            flex: 1;
            overflow-y: auto;
            display: flex;
            flex-direction: column;
            gap: 4px;
        }
        .pl-item {
            display: flex;
            justify-content: space-between;
            align-items: center;
            padding: 10px 12px;
            border-radius: 10px;
            cursor: pointer;
            color: var(--text-sub);
            font-size: 13px;
            font-weight: 600;
            transition: 0.15s;
        }
        .pl-item:hover { background: var(--bg-card); color: #fff; }
        .pl-item.active { background: rgba(30, 215, 96, 0.14); color: var(--accent); }
        .pl-count {
            font-size: 11px;
            background: rgba(255,255,255,0.06);
            padding: 1px 7px;
            border-radius: 10px;
            margin-right: 6px;
        }
        .del-pl {
            color: #71717a;
            background: none;
            border: none;
            cursor: pointer;
            padding: 4px;
            border-radius: 6px;
            transition: 0.15s;
        }
        .del-pl:hover { color: #ef4444; background: rgba(239, 68, 68, 0.12); }

        .main {
            flex: 1;
            position: relative;
            background: var(--bg-panel);
            border: 1px solid var(--border);
            border-radius: 16px;
            overflow-y: auto;
            overflow-x: hidden;
        }
        .ambient-bg {
            position: absolute;
            top: -40px;
            left: 0;
            right: 0;
            height: 280px;
            background-size: cover;
            background-position: center;
            filter: blur(75px) saturate(180%);
            opacity: 0.25;
            pointer-events: none;
            transition: background-image 0.8s ease;
        }
        .main-content {
            position: relative;
            z-index: 2;
            padding: 20px 24px;
        }

        .search-bar {
            display: flex;
            gap: 10px;
            margin-bottom: 24px;
            position: sticky;
            top: 0;
            z-index: 15;
            background: rgba(17, 17, 20, 0.8);
            backdrop-filter: blur(16px);
            padding: 10px;
            border-radius: 16px;
            border: 1px solid var(--border);
        }
        .search-input-wrap {
            flex: 1;
            display: flex;
            align-items: center;
            background: rgba(255, 255, 255, 0.06);
            border-radius: 12px;
            padding: 0 14px;
            border: 1px solid transparent;
            transition: 0.2s;
        }
        .search-input-wrap:focus-within {
            border-color: var(--accent);
            background: rgba(255, 255, 255, 0.09);
        }
        .search-input-wrap input {
            flex: 1;
            padding: 11px 10px;
            border: none;
            background: transparent;
            color: #fff;
            font-family: inherit;
            font-size: 14px;
            outline: none;
            min-width: 0;
        }
        .search-btn {
            padding: 0 22px;
            border-radius: 12px;
            border: none;
            background: var(--accent);
            color: #000;
            font-family: inherit;
            font-size: 14px;
            font-weight: 800;
            cursor: pointer;
            transition: 0.2s;
            white-space: nowrap;
        }
        .search-btn:hover { background: var(--accent-hover); transform: translateY(-1px); }

        .section-header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 16px;
            flex-wrap: wrap;
            gap: 10px;
        }
        .section-title { font-size: 20px; font-weight: 800; }
        .header-tools { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
        .status-badge {
            font-size: 12px;
            font-weight: 600;
            color: var(--accent);
            background: rgba(30, 215, 96, 0.1);
            border: 1px solid rgba(30, 215, 96, 0.2);
            padding: 4px 12px;
            border-radius: 20px;
        }
        .play-all-btn {
            background: var(--accent);
            color: #000;
            border: none;
            padding: 6px 14px;
            border-radius: 20px;
            font-family: inherit;
            font-size: 12px;
            font-weight: 800;
            cursor: pointer;
            display: flex;
            align-items: center;
            gap: 6px;
        }
        .play-all-btn:hover { background: var(--accent-hover); }

        .track-list { display: flex; flex-direction: column; gap: 6px; }
        .track {
            display: flex;
            align-items: center;
            gap: 14px;
            padding: 9px 14px;
            border-radius: 12px;
            background: var(--bg-card);
            border: 1px solid transparent;
            transition: all 0.18s ease;
            cursor: pointer;
        }
        .track:hover {
            background: var(--bg-card-hover);
            border-color: var(--border);
            transform: translateX(-2px);
        }
        .track.playing {
            background: linear-gradient(90deg, rgba(30, 215, 96, 0.16), rgba(30, 215, 96, 0.04));
            border-color: rgba(30, 215, 96, 0.35);
        }
        .track-num {
            width: 24px;
            text-align: center;
            color: var(--text-sub);
            font-size: 13px;
            font-weight: 700;
        }
        .track img {
            width: 50px;
            height: 50px;
            border-radius: 8px;
            object-fit: cover;
            box-shadow: 0 4px 10px rgba(0,0,0,0.4);
            background: #1f1f23;
        }
        .track-info { flex: 1; min-width: 0; }
        .track-title {
            font-size: 14px;
            font-weight: 700;
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
        }
        .track.playing .track-title { color: var(--accent); }
        .track-artist { font-size: 12px; color: var(--text-sub); margin-top: 2px; }

        .track-actions { display: flex; align-items: center; gap: 6px; }
        .pill-btn {
            display: inline-flex;
            align-items: center;
            gap: 5px;
            background: rgba(255, 255, 255, 0.07);
            border: 1px solid var(--border);
            color: #e4e4e7;
            padding: 6px 11px;
            border-radius: 20px;
            font-family: inherit;
            font-size: 12px;
            font-weight: 600;
            cursor: pointer;
            text-decoration: none;
            transition: 0.15s;
            white-space: nowrap;
        }
        .pill-btn:hover { background: rgba(255, 255, 255, 0.16); color: #fff; }
        .pill-btn.saved {
            border-color: rgba(30, 215, 96, 0.45);
            color: var(--accent);
            background: rgba(30, 215, 96, 0.14);
        }
        .pill-btn.saving {
            border-color: #eab308;
            color: #fde047;
            background: rgba(234, 179, 8, 0.12);
        }
        .pill-btn.danger:hover {
            border-color: #ef4444;
            color: #ef4444;
            background: rgba(239, 68, 68, 0.12);
        }

        .eq-bars {
            display: inline-flex;
            align-items: flex-end;
            gap: 2px;
            height: 14px;
            width: 16px;
            justify-content: center;
        }
        .eq-bars span {
            width: 3px;
            background: var(--accent);
            border-radius: 2px;
            animation: eq 0.8s ease-in-out infinite alternate;
        }
        .eq-bars span:nth-child(2) { animation-delay: 0.2s; height: 100%; }
        .eq-bars span:nth-child(3) { animation-delay: 0.4s; height: 60%; }
        @keyframes eq { 0% { height: 25%; } 100% { height: 100%; } }

        .player-bar {
            height: 94px;
            background: rgba(14, 14, 17, 0.94);
            backdrop-filter: blur(24px);
            border-top: 1px solid var(--border);
            padding: 0 24px;
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 16px;
        }

        .now-playing {
            display: flex;
            align-items: center;
            gap: 14px;
            width: 26%;
            min-width: 180px;
        }
        .now-playing img {
            width: 56px;
            height: 56px;
            border-radius: 10px;
            object-fit: cover;
            box-shadow: 0 6px 16px rgba(0,0,0,0.5);
            background: #1f1f23;
        }

        .controls-center {
            direction: ltr;
            flex: 1;
            max-width: 520px;
            display: flex;
            flex-direction: column;
            align-items: center;
            gap: 8px;
        }
        .buttons {
            display: flex;
            align-items: center;
            gap: 18px;
        }
        .ctrl-btn {
            background: none;
            border: none;
            color: var(--text-sub);
            cursor: pointer;
            display: flex;
            align-items: center;
            justify-content: center;
            padding: 6px;
            border-radius: 50%;
            transition: 0.15s;
            position: relative;
        }
        .ctrl-btn:hover { color: #fff; background: rgba(255,255,255,0.08); }
        .ctrl-btn.active { color: var(--accent); }

        .play-main {
            width: 44px;
            height: 44px;
            border-radius: 50%;
            background: #fff;
            color: #000;
            border: none;
            cursor: pointer;
            display: flex;
            align-items: center;
            justify-content: center;
            box-shadow: 0 4px 14px rgba(255,255,255,0.2);
            transition: 0.18s;
        }
        .play-main:hover { transform: scale(1.07); background: var(--accent); }

        .progress-wrap {
            width: 100%;
            display: flex;
            align-items: center;
            gap: 10px;
            font-size: 11px;
            font-weight: 600;
            color: var(--text-sub);
            font-variant-numeric: tabular-nums;
        }
        input[type="range"] {
            flex: 1;
            accent-color: var(--accent);
            cursor: pointer;
            height: 4px;
            border-radius: 4px;
        }

        .extra-tools {
            width: 28%;
            display: flex;
            align-items: center;
            justify-content: flex-end;
            gap: 8px;
        }
        .tool-chip {
            background: rgba(255, 255, 255, 0.06);
            border: 1px solid var(--border);
            color: #e4e4e7;
            padding: 5px 10px;
            border-radius: 10px;
            font-family: inherit;
            font-size: 11px;
            font-weight: 700;
            cursor: pointer;
            display: inline-flex;
            align-items: center;
            gap: 5px;
            transition: 0.15s;
            white-space: nowrap;
        }
        .tool-chip:hover { background: rgba(255, 255, 255, 0.14); color: #fff; }
        .tool-chip.active { border-color: var(--accent); color: var(--accent); background: rgba(30, 215, 96, 0.14); }
        .vol-box {
            direction: ltr;
            display: flex;
            align-items: center;
            gap: 6px;
            color: var(--text-sub);
        }

        .modal-overlay {
            position: fixed;
            inset: 0;
            background: rgba(0, 0, 0, 0.75);
            backdrop-filter: blur(10px);
            display: none;
            align-items: center;
            justify-content: center;
            z-index: 100;
            padding: 16px;
        }
        .modal-overlay.open { display: flex; }
        .modal-box {
            background: #18181c;
            border: 1px solid var(--border);
            border-radius: 18px;
            width: 100%;
            max-width: 420px;
            padding: 22px;
            box-shadow: 0 24px 48px rgba(0,0,0,0.65);
            max-height: 85vh;
            display: flex;
            flex-direction: column;
        }
        .modal-header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 14px;
        }
        .modal-title { font-size: 17px; font-weight: 800; }
        .modal-input {
            width: 100%;
            padding: 11px 14px;
            border-radius: 10px;
            border: 1px solid var(--border);
            background: #0f0f12;
            color: #fff;
            font-family: inherit;
            font-size: 14px;
            margin-bottom: 14px;
            outline: none;
        }
        .modal-input:focus { border-color: var(--accent); }
        .modal-list { display: flex; flex-direction: column; gap: 6px; max-height: 240px; overflow-y: auto; margin-bottom: 14px; }
        .modal-pl-option {
            padding: 11px 14px;
            border-radius: 10px;
            background: var(--bg-card);
            cursor: pointer;
            font-size: 14px;
            font-weight: 600;
            display: flex;
            justify-content: space-between;
            align-items: center;
        }
        .modal-pl-option:hover { background: rgba(30, 215, 96, 0.16); color: var(--accent); }
        .modal-actions { display: flex; justify-content: flex-end; gap: 8px; }

        .lyrics-body {
            flex: 1;
            overflow-y: auto;
            background: rgba(0, 0, 0, 0.3);
            border: 1px solid var(--border);
            border-radius: 12px;
            padding: 16px;
            font-size: 15px;
            line-height: 1.9;
            color: #e4e4e7;
            white-space: pre-wrap;
            text-align: center;
            margin-bottom: 14px;
        }

        .mobile-nav {
            display: none;
            height: 58px;
            background: #0d0d10;
            border-top: 1px solid var(--border);
            justify-content: space-around;
            align-items: center;
        }
        .mob-tab {
            background: none;
            border: none;
            color: var(--text-sub);
            font-family: inherit;
            font-size: 11px;
            font-weight: 700;
            display: flex;
            flex-direction: column;
            align-items: center;
            gap: 3px;
            cursor: pointer;
        }
        .mob-tab.active { color: var(--accent); }

        @media (max-width: 820px) {
            .layout { padding: 6px 6px 0 6px; }
            .sidebar { display: none; }
            .main-content { padding: 14px; }
            .player-bar {
                height: auto;
                flex-wrap: wrap;
                padding: 10px 14px;
                gap: 10px;
            }
            .now-playing { width: 56%; min-width: 0; }
            .now-playing img { width: 44px; height: 44px; }
            .extra-tools { width: auto; flex: 1; justify-content: flex-end; }
            .vol-box { display: none; }
            .controls-center { order: 3; width: 100%; max-width: 100%; }
            .mobile-nav { display: flex; }
        }
    </style>
</head>
<body>

<div class="layout">
    <div class="sidebar">
        <div class="brand">
            <div class="brand-icon">
                <svg width="20" height="20" viewBox="0 0 24 24" fill="currentColor"><path d="M12 3v10.55c-.59-.34-1.27-.55-2-.55-2.21 0-4 1.79-4 4s1.79 4 4 4 4-1.79 4-4V7h4V3h-6z"/></svg>
            </div>
            <span class="brand-name">xcode</span>
            <span class="brand-tag">TURBO</span>
        </div>

        <button class="nav-btn active" id="nav-search" onclick="showSearchView()">
            <div class="nav-btn-left">
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/></svg>
                <span>البحث والاستكشاف</span>
            </div>
        </button>

        <button class="nav-btn" id="nav-offline" onclick="showOfflineView()">
            <div class="nav-btn-left">
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><path d="M12 2v13m0 0l-4-4m4 4l4-4M4 17v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2"/></svg>
                <span>المحفوظات</span>
            </div>
            <span class="nav-badge" id="offline-count-badge">0</span>
        </button>

        <div class="pl-header">
            <span>قوائم التشغيل</span>
            <button class="add-pl-btn" title="إنشاء قائمة جديدة" onclick="openCreateModal()">
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><path d="M12 5v14M5 12h14"/></svg>
            </button>
        </div>
        <div class="playlist-list" id="playlist-sidebar"></div>
    </div>

    <div class="main">
        <div class="ambient-bg" id="ambient-bg"></div>
        <div class="main-content">
            <div class="search-bar">
                <div class="search-input-wrap">
                    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#a1a1aa" stroke-width="2"><circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/></svg>
                    <input type="text" id="query" value="بيق سام" placeholder="ابحث عن أغنية، فنان، أو الصق رابط بلاي ليست يوتيوب..." onkeydown="if(event.key==='Enter') searchSongs()">
                </div>
                <button class="search-btn" onclick="searchSongs()">بحث</button>
            </div>

            <div class="section-header">
                <div class="section-title" id="view-title">نتائج البحث</div>
                <div class="header-tools">
                    <button class="play-all-btn" onclick="playTrackAt(0)">
                        <svg width="13" height="13" viewBox="0 0 24 24" fill="currentColor"><path d="M8 5v14l11-7z"/></svg>
                        <span>تشغيل الكل</span>
                    </button>
                    <div class="status-badge" id="status">جاهز</div>
                </div>
            </div>

            <div class="track-list" id="track-list"></div>
        </div>
    </div>
</div>

<div class="player-bar">
    <div class="now-playing">
        <img id="np-img" src="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='60' height='60'%3E%3Crect width='60' height='60' fill='%231f1f23'/%3E%3C/svg%3E">
        <div class="track-info">
            <div class="track-title" id="np-title">اختر أغنية للتشغيل</div>
            <div class="track-artist" id="np-artist">xcode turbo engine</div>
        </div>
    </div>

    <div class="controls-center">
        <div class="buttons">
            <button class="ctrl-btn" id="shuffle-btn" onclick="toggleShuffle()" title="تشغيل عشوائي">
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M16 3h5v5M4 20L21 3M21 16v5h-5M15 15l6 6M4 4l5 5"/></svg>
            </button>
            <button class="ctrl-btn" onclick="prevTrack()" title="الأغنية السابقة">
                <svg width="20" height="20" viewBox="0 0 24 24" fill="currentColor"><path d="M6 6h2v12H6zm3.5 6l8.5 6V6z"/></svg>
            </button>
            <button class="play-main" id="play-pause-btn" onclick="togglePlay()" title="تشغيل / إيقاف">
                <svg width="20" height="20" viewBox="0 0 24 24" fill="currentColor"><path d="M8 5v14l11-7z"/></svg>
            </button>
            <button class="ctrl-btn" onclick="nextTrack()" title="الأغنية التالية">
                <svg width="20" height="20" viewBox="0 0 24 24" fill="currentColor"><path d="M6 18l8.5-6L6 6v12zM16 6v12h2V6h-2z"/></svg>
            </button>
            <button class="ctrl-btn" id="repeat-btn" onclick="toggleRepeat()" title="تكرار الأغنية">
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M17 1l4 4-4 4"/><path d="M3 11V9a4 4 0 0 1 4-4h14"/><path d="M7 23l-4-4 4-4"/><path d="M21 13v2a4 4 0 0 1-4 4H3"/></svg>
            </button>
            <button class="ctrl-btn active" id="radio-btn" onclick="toggleAutoRadio()" title="راديو تلقائي عند انتهاء القائمة">
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="2"/><path d="M16.24 7.76a6 6 0 0 1 0 8.49m-8.48-.01a6 6 0 0 1 0-8.49m11.31-2.82a10 10 0 0 1 0 14.14m-14.14 0a10 10 0 0 1 0-14.14"/></svg>
            </button>
        </div>
        <div class="progress-wrap">
            <span id="curr-time">0:00</span>
            <input type="range" id="seek-bar" value="0" min="0" max="100" oninput="seekAudio(this.value)">
            <span id="dur-time">0:00</span>
        </div>
    </div>

    <div class="extra-tools">
        <button class="tool-chip" onclick="openLyricsModal()" title="كلمات الأغنية">
            <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><path d="M12 1a3 3 0 0 0-3 3v8a3 3 0 0 0 6 0V4a3 3 0 0 0-3-3z"/><path d="M19 10v2a7 7 0 0 1-14 0v-2"/><line x1="12" y1="19" x2="12" y2="23"/></svg>
            <span>كلمات</span>
        </button>
        <button class="tool-chip" id="timer-btn" onclick="openTimerModal()" title="مؤقت النوم">
            <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/></svg>
            <span id="timer-label">مؤقت</span>
        </button>
        <div class="vol-box">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><path d="M15.54 8.46a5 5 0 0 1 0 7.07"/></svg>
            <input type="range" min="0" max="1" step="0.05" value="1" oninput="audio.volume = this.value" style="width: 75px;">
        </div>
    </div>
</div>

<div class="mobile-nav">
    <button class="mob-tab active" id="mob-search" onclick="showSearchView()">
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/></svg>
        <span>البحث</span>
    </button>
    <button class="mob-tab" id="mob-offline" onclick="showOfflineView()">
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><path d="M12 2v13m0 0l-4-4m4 4l4-4M4 17v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2"/></svg>
        <span>المحفوظات</span>
    </button>
    <button class="mob-tab" id="mob-playlists" onclick="openMobilePlaylistsModal()">
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><line x1="8" y1="6" x2="21" y2="6"/><line x1="8" y1="12" x2="21" y2="12"/><line x1="8" y1="18" x2="21" y2="18"/><line x1="3" y1="6" x2="3.01" y2="6"/><line x1="3" y1="12" x2="3.01" y2="12"/><line x1="3" y1="18" x2="3.01" y2="18"/></svg>
        <span>قوائمي</span>
    </button>
    <button class="mob-tab" onclick="openCreateModal()">
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><path d="M12 5v14M5 12h14"/></svg>
        <span>قائمة جديدة</span>
    </button>
</div>

<div class="modal-overlay" id="create-modal" onclick="if(event.target===this) closeModals()">
    <div class="modal-box">
        <div class="modal-header">
            <div class="modal-title">إنشاء قائمة تشغيل جديدة</div>
        </div>
        <input type="text" class="modal-input" id="new-pl-name" placeholder="اسم القائمة (مثلاً: أغاني السيارة)..." onkeydown="if(event.key==='Enter') confirmCreatePlaylist()">
        <div class="modal-actions">
            <button class="pill-btn" onclick="closeModals()">إلغاء</button>
            <button class="search-btn" style="padding: 8px 18px;" onclick="confirmCreatePlaylist()">إنشاء</button>
        </div>
    </div>
</div>

<div class="modal-overlay" id="add-modal" onclick="if(event.target===this) closeModals()">
    <div class="modal-box">
        <div class="modal-header">
            <div class="modal-title">إضافة إلى قائمة تشغيل</div>
        </div>
        <div class="modal-list" id="modal-pl-list"></div>
        <div class="modal-actions">
            <button class="pill-btn" onclick="closeModals()">إغلاق</button>
        </div>
    </div>
</div>

<div class="modal-overlay" id="mob-pl-modal" onclick="if(event.target===this) closeModals()">
    <div class="modal-box">
        <div class="modal-header">
            <div class="modal-title">قوائم التشغيل المحفوظة</div>
            <button class="pill-btn" onclick="closeModals(); openCreateModal()">+ جديدة</button>
        </div>
        <div class="modal-list" id="mob-pl-list"></div>
        <div class="modal-actions">
            <button class="pill-btn" onclick="closeModals()">إغلاق</button>
        </div>
    </div>
</div>

<div class="modal-overlay" id="lyrics-modal" onclick="if(event.target===this) closeModals()">
    <div class="modal-box" style="max-width: 480px;">
        <div class="modal-header">
            <div class="modal-title" id="lyrics-song-title">كلمات الأغنية</div>
            <div style="display:flex; gap:6px;">
                <button class="pill-btn" onclick="changeLyricsFont(-1)">A-</button>
                <button class="pill-btn" onclick="changeLyricsFont(1)">A+</button>
            </div>
        </div>
        <div class="lyrics-body" id="lyrics-content">اختر أغنية لعرض كلماتها.</div>
        <div class="modal-actions">
            <button class="pill-btn" onclick="closeModals()">إغلاق</button>
        </div>
    </div>
</div>

<div class="modal-overlay" id="timer-modal" onclick="if(event.target===this) closeModals()">
    <div class="modal-box" style="max-width: 340px;">
        <div class="modal-header">
            <div class="modal-title">مؤقت إيقاف التشغيل</div>
        </div>
        <div class="modal-list">
            <div class="modal-pl-option" onclick="setSleepTimer(15)"><span>بعد 15 دقيقة</span></div>
            <div class="modal-pl-option" onclick="setSleepTimer(30)"><span>بعد 30 دقيقة</span></div>
            <div class="modal-pl-option" onclick="setSleepTimer(45)"><span>بعد 45 دقيقة</span></div>
            <div class="modal-pl-option" onclick="setSleepTimer(60)"><span>بعد ساعة واحدة (60 دقيقة)</span></div>
            <div class="modal-pl-option" style="color:#ef4444;" onclick="setSleepTimer(0)"><span>إلغاء المؤقت</span></div>
        </div>
        <div class="modal-actions">
            <button class="pill-btn" onclick="closeModals()">إغلاق</button>
        </div>
    </div>
</div>

<audio id="audio-el" preload="auto"></audio>

<script>
    if ('serviceWorker' in navigator) {
        navigator.serviceWorker.register('/sw.js').catch(() => {});
    }

    const audio = document.getElementById("audio-el");
    const statusEl = document.getElementById("status");
    const playBtn = document.getElementById("play-pause-btn");
    const seekBar = document.getElementById("seek-bar");

    const ICON_PLAY = '<svg width="20" height="20" viewBox="0 0 24 24" fill="currentColor"><path d="M8 5v14l11-7z"/></svg>';
    const ICON_PAUSE = '<svg width="20" height="20" viewBox="0 0 24 24" fill="currentColor"><path d="M6 19h4V5H6v14zm8-14v14h4V5h-4z"/></svg>';
    const ICON_LOAD = '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><path d="M12 2v4M12 18v4M4.93 4.93l2.83 2.83M16.24 16.24l2.83 2.83M2 12h4M18 12h4"/></svg>';

    let currentQueue = [];
    let currentIndex = -1;
    let searchResults = [];
    let currentViewMode = "search";
    let activePlaylistName = null;
    let isShuffle = false;
    let isRepeat = false;
    let autoRadio = true;
    let streamQuality = "high";
    let pendingSongToAdd = null;
    let sleepTimerInterval = null;
    let sleepEndTime = null;
    let lyricsFontSize = 15;
    let playStartTime = 0;

    let offlineDB = null;
    let savedIds = new Set();
    let savingIds = new Set();
    let prefetchedIds = new Set();
    let activeObjectUrls = [];

    let playlists = JSON.parse(localStorage.getItem("xcode_playlists") || '{"المفضلة ❤️": []}');

    function initOfflineDB() {
        return new Promise((resolve) => {
            const req = indexedDB.open("xcode_offline_db", 1);
            req.onupgradeneeded = (e) => {
                const db = e.target.result;
                if (!db.objectStoreNames.contains("songs")) {
                    db.createObjectStore("songs", { keyPath: "id" });
                }
            };
            req.onsuccess = (e) => {
                offlineDB = e.target.result;
                refreshSavedIds().then(resolve);
            };
            req.onerror = () => resolve();
        });
    }

    function refreshSavedIds() {
        return new Promise((resolve) => {
            if (!offlineDB) return resolve();
            const tx = offlineDB.transaction("songs", "readonly");
            const req = tx.objectStore("songs").getAllKeys();
            req.onsuccess = () => {
                savedIds = new Set(req.result || []);
                document.getElementById("offline-count-badge").textContent = savedIds.size;
                resolve();
            };
            req.onerror = () => resolve();
        });
    }

    function getAllOfflineSongs() {
        return new Promise((resolve) => {
            if (!offlineDB) return resolve([]);
            const tx = offlineDB.transaction("songs", "readonly");
            const req = tx.objectStore("songs").getAll();
            req.onsuccess = () => {
                const items = req.result || [];
                items.sort((a, b) => (b.savedAt || 0) - (a.savedAt || 0));
                resolve(items);
            };
            req.onerror = () => resolve([]);
        });
    }

    function getOfflineSong(id) {
        return new Promise((resolve) => {
            if (!offlineDB) return resolve(null);
            const tx = offlineDB.transaction("songs", "readonly");
            const req = tx.objectStore("songs").get(id);
            req.onsuccess = () => resolve(req.result || null);
            req.onerror = () => resolve(null);
        });
    }

    async function saveSongOffline(index, e) {
        e.stopPropagation();
        const song = currentQueue[index];
        if (!song || !offlineDB || savedIds.has(song.id) || savingIds.has(song.id)) return;

        savingIds.add(song.id);
        renderCurrentView();
        statusEl.textContent = `جاري حفظ "${song.title}" للاستماع بدون إنترنت...`;

        try {
            const audioRes = await fetch(`/download/${song.id}?title=${encodeURIComponent(song.title)}`);
            if (!audioRes.ok) throw new Error("Stream failed");
            const audioBlob = await audioRes.blob();

            let thumbBlob = null;
            try {
                const imgRes = await fetch(song.thumbnail);
                if (imgRes.ok) thumbBlob = await imgRes.blob();
            } catch (_) {}

            const record = {
                id: song.id,
                title: song.title,
                artist: song.artist,
                thumbnail: song.thumbnail,
                audioBlob: audioBlob,
                thumbBlob: thumbBlob,
                sizeBytes: audioBlob.size,
                savedAt: Date.now()
            };

            await new Promise((resolve, reject) => {
                const tx = offlineDB.transaction("songs", "readwrite");
                tx.objectStore("songs").put(record);
                tx.oncomplete = resolve;
                tx.onerror = reject;
            });

            savingIds.delete(song.id);
            await refreshSavedIds();
            renderCurrentView();
            const mb = (audioBlob.size / (1024 * 1024)).toFixed(1);
            statusEl.textContent = `تم حفظ الأغنية داخل التطبيق (${mb} MB)`;
        } catch (err) {
            savingIds.delete(song.id);
            renderCurrentView();
            statusEl.textContent = "تعذر حفظ الأغنية، تأكد من الاتصال بالإنترنت";
        }
    }

    async function deleteOfflineSong(id, e) {
        e.stopPropagation();
        if (!offlineDB) return;
        await new Promise((resolve) => {
            const tx = offlineDB.transaction("songs", "readwrite");
            tx.objectStore("songs").delete(id);
            tx.oncomplete = resolve;
            tx.onerror = resolve;
        });
        await refreshSavedIds();
        if (currentViewMode === "offline") {
            await showOfflineView();
        } else {
            renderCurrentView();
        }
        statusEl.textContent = "تم حذف الأغنية من المحفوظات";
    }

    function savePlaylists() {
        localStorage.setItem("xcode_playlists", JSON.stringify(playlists));
        renderSidebar();
    }

    function renderSidebar() {
        const container = document.getElementById("playlist-sidebar");
        container.innerHTML = "";
        Object.keys(playlists).forEach(name => {
            const div = document.createElement("div");
            div.className = "pl-item" + (currentViewMode === "playlist" && activePlaylistName === name ? " active" : "");
            div.innerHTML = `
                <span onclick="openPlaylist('${name}')" style="flex:1; display:flex; align-items:center;">
                    <span>${name}</span>
                    <span class="pl-count">${playlists[name].length}</span>
                </span>
                ${name !== "المفضلة ❤️" ? `<button class="del-pl" onclick="deletePlaylist('${name}')" title="حذف القائمة">✕</button>` : ""}
            `;
            container.appendChild(div);
        });
    }

    function openMobilePlaylistsModal() {
        const listEl = document.getElementById("mob-pl-list");
        listEl.innerHTML = "";
        Object.keys(playlists).forEach(name => {
            const item = document.createElement("div");
            item.className = "modal-pl-option";
            item.innerHTML = `<span>${name}</span><span style="color:#a1a1aa; font-size:12px;">${playlists[name].length} أغنية</span>`;
            item.onclick = () => {
                closeModals();
                openPlaylist(name);
            };
            listEl.appendChild(item);
        });
        document.getElementById("mob-pl-modal").classList.add("open");
    }

    function openCreateModal() {
        document.getElementById("new-pl-name").value = "";
        document.getElementById("create-modal").classList.add("open");
        setTimeout(() => document.getElementById("new-pl-name").focus(), 50);
    }

    function confirmCreatePlaylist() {
        const name = document.getElementById("new-pl-name").value.trim();
        if (name) {
            if (!playlists[name]) playlists[name] = [];
            savePlaylists();
            closeModals();
            openPlaylist(name);
        }
    }

    function closeModals() {
        ["create-modal", "add-modal", "mob-pl-modal", "lyrics-modal", "timer-modal"].forEach(id => {
            document.getElementById(id).classList.remove("open");
        });
    }

    function deletePlaylist(name) {
        delete playlists[name];
        if (currentViewMode === "playlist" && activePlaylistName === name) showSearchView();
        savePlaylists();
    }

    function openAddModal(index, e) {
        e.stopPropagation();
        pendingSongToAdd = currentQueue[index];
        const listEl = document.getElementById("modal-pl-list");
        listEl.innerHTML = "";
        Object.keys(playlists).forEach(name => {
            const item = document.createElement("div");
            item.className = "modal-pl-option";
            item.innerHTML = `<span>${name}</span><span style="color:#a1a1aa; font-size:12px;">${playlists[name].length} أغنية</span>`;
            item.onclick = () => {
                if (!playlists[name].some(s => s.id === pendingSongToAdd.id)) {
                    playlists[name].push(pendingSongToAdd);
                    savePlaylists();
                    statusEl.textContent = `أُضيفت إلى "${name}"`;
                } else {
                    statusEl.textContent = "موجودة مسبقاً في القائمة";
                }
                closeModals();
            };
            listEl.appendChild(item);
        });
        document.getElementById("add-modal").classList.add("open");
    }

    function removeFromPlaylist(index, e) {
        e.stopPropagation();
        playlists[activePlaylistName].splice(index, 1);
        savePlaylists();
        renderTracks(playlists[activePlaylistName]);
    }

    function setNavActive(mode) {
        currentViewMode = mode;
        document.getElementById("nav-search").classList.toggle("active", mode === "search");
        document.getElementById("nav-offline").classList.toggle("active", mode === "offline");
        document.getElementById("mob-search").classList.toggle("active", mode === "search");
        document.getElementById("mob-offline").classList.toggle("active", mode === "offline");
        document.getElementById("mob-playlists").classList.toggle("active", mode === "playlist");
        renderSidebar();
    }

    function showSearchView() {
        activePlaylistName = null;
        setNavActive("search");
        document.getElementById("view-title").textContent = "نتائج البحث";
        renderTracks(searchResults);
    }

    async function showOfflineView() {
        activePlaylistName = null;
        setNavActive("offline");
        const savedList = await getAllOfflineSongs();
        const totalBytes = savedList.reduce((acc, item) => acc + (item.sizeBytes || 0), 0);
        const totalMB = (totalBytes / (1024 * 1024)).toFixed(1);
        document.getElementById("view-title").textContent = `المحفوظات بدون إنترنت (${savedList.length})`;
        statusEl.textContent = `المساحة المستخدمة: ${totalMB} MB`;
        renderTracks(savedList);
    }

    function openPlaylist(name) {
        activePlaylistName = name;
        setNavActive("playlist");
        document.getElementById("view-title").textContent = name;
        renderTracks(playlists[name]);
        prefetchIds(playlists[name].slice(0, 6).map(s => s.id));
    }

    function renderCurrentView() {
        if (currentViewMode === "offline") {
            showOfflineView();
        } else if (currentViewMode === "playlist" && activePlaylistName) {
            renderTracks(playlists[activePlaylistName]);
        } else {
            renderTracks(searchResults);
        }
    }

    function prefetchIds(ids) {
        if (!navigator.onLine) return;
        const fresh = ids.filter(id => id && !savedIds.has(id) && !prefetchedIds.has(id));
        if (fresh.length === 0) return;
        fresh.forEach(id => prefetchedIds.add(id));
        fetch("/prefetch", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ ids: fresh })
        }).catch(() => {});
    }

    async function searchSongs() {
        const q = document.getElementById("query").value.trim();
        if (!q) return;

        if (!navigator.onLine) {
            statusEl.textContent = "أنت غير متصل بالإنترنت — تم الانتقال للمحفوظات";
            showOfflineView();
            return;
        }

        activePlaylistName = null;
        setNavActive("search");
        document.getElementById("view-title").textContent = q.includes("list=") ? "قائمة تشغيل يوتيوب" : `نتائج البحث: ${q}`;
        statusEl.textContent = "جاري البحث...";

        try {
            const t0 = performance.now();
            const res = await fetch(`/search?q=${encodeURIComponent(q)}`);
            if (!res.ok) throw new Error("Server error");
            searchResults = await res.json();
            const sec = ((performance.now() - t0) / 1000).toFixed(2);
            statusEl.textContent = `${searchResults.length} أغنية (${sec} ث) ⚡`;
            renderTracks(searchResults);
            prefetchIds(searchResults.slice(0, 6).map(s => s.id));
        } catch (err) {
            statusEl.textContent = "تعذر جلب النتائج — حاول مرة أخرى";
        }
    }

    function startDownload(e, title) {
        e.stopPropagation();
        statusEl.textContent = `جاري بدء تنزيل الملف: ${title}...`;
    }

    function renderTracks(list) {
        currentQueue = list;
        const container = document.getElementById("track-list");
        container.innerHTML = "";
        if (list.length === 0) {
            container.innerHTML = currentViewMode === "offline"
                ? `<p style="color:#a1a1aa; padding:30px; text-align:center;">لا توجد أغاني محفوظة بعد. اضغط على زر <b>حفظ</b> بجانب أي أغنية للاستماع إليها بدون إنترنت.</p>`
                : `<p style="color:#a1a1aa; padding:30px; text-align:center;">لا توجد أغاني في هذه القائمة بعد.</p>`;
            return;
        }

        list.forEach((s, idx) => {
            const isPlaying = (currentIndex === idx && document.getElementById("np-title").textContent === s.title);
            const isSaved = savedIds.has(s.id);
            const isSaving = savingIds.has(s.id);
            const safeTitle = s.title.replace(/'/g, "").replace(/"/g, "");
            const imgSrc = s.thumbBlob ? URL.createObjectURL(s.thumbBlob) : s.thumbnail;
            if (s.thumbBlob) activeObjectUrls.push(imgSrc);
            const durText = s.duration ? ` • ${s.duration}` : "";

            let offlineBtnHtml = "";
            if (currentViewMode === "offline") {
                const mb = s.sizeBytes ? ` (${(s.sizeBytes / (1024 * 1024)).toFixed(1)} MB)` : "";
                offlineBtnHtml = `<button class="pill-btn danger" onclick="deleteOfflineSong('${s.id}', event)">حذف${mb}</button>`;
            } else if (isSaving) {
                offlineBtnHtml = `<button class="pill-btn saving" onclick="event.stopPropagation()">جاري الحفظ...</button>`;
            } else if (isSaved) {
                offlineBtnHtml = `<button class="pill-btn saved" onclick="event.stopPropagation()">✓ محفوظة</button>`;
            } else {
                offlineBtnHtml = `<button class="pill-btn" onclick="saveSongOffline(${idx}, event)" title="حفظ داخل التطبيق للاستماع بدون إنترنت">
                    <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><path d="M12 2v13m0 0l-4-4m4 4l4-4M4 17v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2"/></svg>
                    <span>حفظ</span>
                </button>`;
            }

            const div = document.createElement("div");
            div.className = "track" + (isPlaying ? " playing" : "");
            div.onmouseenter = () => prefetchIds([s.id]);
            div.onclick = () => playTrackAt(idx);
            div.innerHTML = `
                <div class="track-num">
                    ${isPlaying 
                        ? '<div class="eq-bars"><span></span><span></span><span></span></div>' 
                        : (idx + 1)
                    }
                </div>
                <img src="${imgSrc}">
                <div class="track-info">
                    <div class="track-title">${s.title}</div>
                    <div class="track-artist">${s.artist}${durText}${isSaved && currentViewMode !== "offline" ? " • متاحة بدون إنترنت" : ""}</div>
                </div>
                <div class="track-actions">
                    ${offlineBtnHtml}
                    ${currentViewMode === "playlist"
                        ? `<button class="pill-btn" onclick="removeFromPlaylist(${idx}, event)">إزالة</button>`
                        : `<button class="pill-btn" onclick="openAddModal(${idx}, event)">+ قائمة</button>`
                    }
                    ${currentViewMode !== "offline"
                        ? `<a class="pill-btn" href="/download/${s.id}?title=${encodeURIComponent(s.title)}" onclick="startDownload(event, '${safeTitle}')" title="تنزيل كملف خارجي">M4A</a>`
                        : ""
                    }
                </div>
            `;
            container.appendChild(div);
        });
    }

    function updateMediaSession(song, artworkUrl) {
        if ('mediaSession' in navigator) {
            navigator.mediaSession.metadata = new MediaMetadata({
                title: song.title,
                artist: song.artist,
                album: 'xcode',
                artwork: [
                    { src: artworkUrl, sizes: '320x180', type: 'image/jpeg' }
                ]
            });
            navigator.mediaSession.setActionHandler('play', () => { audio.play(); playBtn.innerHTML = ICON_PAUSE; });
            navigator.mediaSession.setActionHandler('pause', () => { audio.pause(); playBtn.innerHTML = ICON_PLAY; });
            navigator.mediaSession.setActionHandler('previoustrack', prevTrack);
            navigator.mediaSession.setActionHandler('nexttrack', nextTrack);
            navigator.mediaSession.setActionHandler('seekto', (details) => {
                if (details.seekTime && audio.duration) audio.currentTime = details.seekTime;
            });
        }
    }

    audio.onplaying = () => {
        playBtn.innerHTML = ICON_PAUSE;
        const elapsed = playStartTime ? ((performance.now() - playStartTime) / 1000).toFixed(2) : "0.00";
        const song = currentQueue[currentIndex];
        if (song && savedIds.has(song.id)) {
            statusEl.textContent = "يعمل بدون إنترنت ⚡";
        } else {
            statusEl.textContent = `انطلق خلال ${elapsed} ث ⚡`;
        }
    };

    audio.onerror = () => {
        const curSrc = audio.getAttribute("src") || "";
        const song = currentQueue[currentIndex];
        if (navigator.onLine && song && curSrc.includes("/stream/") && !curSrc.includes("fallback=1")) {
            statusEl.textContent = "جاري التشغيل عبر المسار البديل...";
            audio.src = `/stream/${song.id}?fallback=1`;
            audio.load();
            audio.play().catch(() => {});
            return;
        }
        if (curSrc) {
            statusEl.textContent = navigator.onLine ? "تعذر التشغيل، جرب أغنية أخرى" : "الأغنية غير محفوظة للعمل بدون إنترنت";
            playBtn.innerHTML = ICON_PLAY;
        }
    };

    async function playTrackAt(index, resumeTime = 0) {
        if (index < 0 || index >= currentQueue.length) return;
        currentIndex = index;
        const song = currentQueue[index];
        playStartTime = performance.now();

        statusEl.textContent = "جاري التشغيل...";
        playBtn.innerHTML = ICON_LOAD;
        audio.pause();

        let thumbUrl = song.thumbnail;
        let audioUrl = `/stream/${song.id}?quality=${streamQuality}`;

        if (savedIds.has(song.id)) {
            const offlineRecord = await getOfflineSong(song.id);
            if (offlineRecord && offlineRecord.audioBlob) {
                audioUrl = URL.createObjectURL(offlineRecord.audioBlob);
                activeObjectUrls.push(audioUrl);
                if (offlineRecord.thumbBlob) {
                    thumbUrl = URL.createObjectURL(offlineRecord.thumbBlob);
                    activeObjectUrls.push(thumbUrl);
                }
            }
        }

        document.getElementById("np-img").src = thumbUrl;
        document.getElementById("ambient-bg").style.backgroundImage = `url('${thumbUrl}')`;
        document.getElementById("np-title").textContent = song.title;
        document.getElementById("np-artist").textContent = song.artist;

        updateMediaSession(song, thumbUrl);

        audio.src = audioUrl;
        audio.load();
        if (resumeTime > 0) {
            audio.onloadedmetadata = () => {
                audio.currentTime = resumeTime;
                audio.onloadedmetadata = null;
            };
        }
        audio.play().catch(() => {});

        renderCurrentView();
        prefetchIds(currentQueue.slice(index + 1, index + 5).map(s => s.id));
    }

    function togglePlay() {
        if (!audio.src) return;
        if (audio.paused) {
            audio.play();
            playBtn.innerHTML = ICON_PAUSE;
        } else {
            audio.pause();
            playBtn.innerHTML = ICON_PLAY;
        }
    }

    function toggleShuffle() {
        isShuffle = !isShuffle;
        document.getElementById("shuffle-btn").classList.toggle("active", isShuffle);
    }

    function toggleRepeat() {
        isRepeat = !isRepeat;
        document.getElementById("repeat-btn").classList.toggle("active", isRepeat);
    }

    function toggleAutoRadio() {
        autoRadio = !autoRadio;
        document.getElementById("radio-btn").classList.toggle("active", autoRadio);
        statusEl.textContent = autoRadio ? "الراديو التلقائي: مفعل" : "الراديو التلقائي: متوقف";
    }

    async function nextTrack() {
        if (currentQueue.length === 0) return;
        if (isShuffle && currentQueue.length > 1) {
            let rand;
            do { rand = Math.floor(Math.random() * currentQueue.length); } while (rand === currentIndex);
            playTrackAt(rand);
        } else if (currentIndex + 1 < currentQueue.length) {
            playTrackAt(currentIndex + 1);
        } else if (autoRadio && navigator.onLine && currentQueue[currentIndex]) {
            const currentSong = currentQueue[currentIndex];
            statusEl.textContent = "راديو تلقائي: جاري جلب أغاني مشابهة...";
            try {
                const res = await fetch(`/search?q=${encodeURIComponent(currentSong.artist + " أغاني")}`);
                const more = await res.json();
                const fresh = more.filter(m => !currentQueue.some(q => q.id === m.id));
                if (fresh.length > 0) {
                    currentQueue = currentQueue.concat(fresh);
                    playTrackAt(currentIndex + 1);
                }
            } catch (e) {}
        }
    }

    function prevTrack() {
        if (audio.currentTime > 3) {
            audio.currentTime = 0;
        } else if (currentIndex - 1 >= 0) {
            playTrackAt(currentIndex - 1);
        }
    }

    audio.onended = () => {
        if (isRepeat) {
            audio.currentTime = 0;
            audio.play();
        } else {
            nextTrack();
        }
    };

    audio.ontimeupdate = () => {
        if (audio.duration) {
            seekBar.value = (audio.currentTime / audio.duration) * 100;
            document.getElementById("curr-time").textContent = formatTime(audio.currentTime);
            document.getElementById("dur-time").textContent = formatTime(audio.duration);
        }
    };

    function seekAudio(val) {
        if (audio.duration) {
            audio.currentTime = (val / 100) * audio.duration;
        }
    }

    function formatTime(sec) {
        const m = Math.floor(sec / 60);
        const s = Math.floor(sec % 60);
        return `${m}:${s < 10 ? "0" : ""}${s}`;
    }

    async function openLyricsModal() {
        const modal = document.getElementById("lyrics-modal");
        const box = document.getElementById("lyrics-content");
        const titleEl = document.getElementById("lyrics-song-title");
        modal.classList.add("open");

        if (currentIndex < 0 || !currentQueue[currentIndex]) {
            titleEl.textContent = "كلمات الأغنية";
            box.textContent = "شغّل أغنية أولاً لعرض كلماتها.";
            return;
        }
        const song = currentQueue[currentIndex];
        titleEl.textContent = song.title;
        box.textContent = "جاري البحث عن كلمات الأغنية...";
        try {
            const res = await fetch(`/lyrics/${song.id}?title=${encodeURIComponent(song.title)}`);
            const data = await res.json();
            box.textContent = data.lyrics || "لم يتم العثور على كلمات متاحة لهذا المقطع.";
        } catch (e) {
            box.textContent = "تعذر جلب الكلمات حالياً.";
        }
    }

    function changeLyricsFont(delta) {
        lyricsFontSize = Math.min(24, Math.max(12, lyricsFontSize + delta));
        document.getElementById("lyrics-content").style.fontSize = lyricsFontSize + "px";
    }

    function openTimerModal() {
        document.getElementById("timer-modal").classList.add("open");
    }

    function setSleepTimer(minutes) {
        closeModals();
        clearInterval(sleepTimerInterval);
        const btn = document.getElementById("timer-btn");
        const lbl = document.getElementById("timer-label");

        if (minutes <= 0) {
            sleepEndTime = null;
            btn.classList.remove("active");
            lbl.textContent = "مؤقت";
            statusEl.textContent = "تم إلغاء مؤقت النوم";
            return;
        }

        sleepEndTime = Date.now() + minutes * 60000;
        btn.classList.add("active");
        statusEl.textContent = `سيتم إيقاف التشغيل بعد ${minutes} دقيقة`;

        sleepTimerInterval = setInterval(() => {
            const rem = sleepEndTime - Date.now();
            if (rem <= 0) {
                clearInterval(sleepTimerInterval);
                audio.pause();
                playBtn.innerHTML = ICON_PLAY;
                btn.classList.remove("active");
                lbl.textContent = "مؤقت";
                statusEl.textContent = "انتهى مؤقت النوم وتم إيقاف الصوت";
            } else {
                const m = Math.ceil(rem / 60000);
                lbl.textContent = `${m} د`;
            }
        }, 1000);
    }

    window.addEventListener("offline", () => {
        statusEl.textContent = "وضع عدم الاتصال — المحفوظات جاهزة";
        if (savedIds.size > 0 && currentViewMode === "search") {
            showOfflineView();
        }
    });

    window.addEventListener("online", () => {
        statusEl.textContent = "عاد الاتصال بالإنترنت";
    });

    (async () => {
        await initOfflineDB();
        renderSidebar();
        if (navigator.onLine) {
            searchSongs();
        } else {
            showOfflineView();
        }
    })();
</script>
</body>
</html>
"""

@app.get("/", response_class=HTMLResponse)
def home():
    return HTML_PAGE

@app.get("/sw.js")
def service_worker():
    return Response(content=SW_JS, media_type="application/javascript")

@app.get("/manifest.json")
def manifest():
    return JSONResponse({
        "name": "xcode",
        "short_name": "xcode",
        "start_url": "/",
        "display": "standalone",
        "background_color": "#09090b",
        "theme_color": "#1ed760"
    })

def extract_initial_data(html: str):
    for marker in ("var ytInitialData = ", 'window["ytInitialData"] = '):
        idx = html.find(marker)
        if idx != -1:
            try:
                decoder = json.JSONDecoder()
                data, _ = decoder.raw_decode(html, idx + len(marker))
                return data
            except Exception:
                pass
    return None

def run_yt_search(query: str):
    q_key = query.strip().lower()
    if q_key in SEARCH_CACHE:
        return SEARCH_CACHE[q_key]

    results = []
    try:
        r = search_session.get(
            "https://www.youtube.com/results",
            params={"search_query": query, "hl": "ar", "gl": "IQ"},
            timeout=4,
        )
        if r.ok:
            data = extract_initial_data(r.text)
            if data:
                def walk(node):
                    if isinstance(node, dict):
                        if "videoRenderer" in node:
                            vr = node["videoRenderer"]
                            vid = vr.get("videoId")
                            runs = vr.get("title", {}).get("runs", [])
                            if vid and runs and not any(x["id"] == vid for x in results):
                                owner = vr.get("ownerText", {}).get("runs", [{}])[0].get("text", "YouTube")
                                dur = vr.get("lengthText", {}).get("simpleText", "")
                                results.append({
                                    "id": vid,
                                    "title": runs[0].get("text", ""),
                                    "artist": owner,
                                    "duration": dur,
                                    "thumbnail": f"https://i.ytimg.com/vi/{vid}/mqdefault.jpg"
                                })
                        else:
                            for v in node.values():
                                walk(v)
                    elif isinstance(node, list):
                        for i in node:
                            walk(i)
                walk(data)
    except Exception:
        pass

    if not results:
        try:
            with yt_dlp.YoutubeDL({"extract_flat": "in_playlist", "quiet": True, "no_warnings": True}) as ydl:
                info = ydl.extract_info(f"ytsearch15:{query}", download=False)
                for e in info.get("entries", []):
                    vid = e.get("id")
                    if vid and not any(x["id"] == vid for x in results):
                        results.append({
                            "id": vid,
                            "title": e.get("title", "بدون عنوان"),
                            "artist": e.get("uploader") or e.get("channel") or "YouTube",
                            "duration": "",
                            "thumbnail": f"https://i.ytimg.com/vi/{vid}/mqdefault.jpg"
                        })
        except Exception:
            pass

    if results:
        SEARCH_CACHE[q_key] = results
    return results

@app.get("/search")
def search(q: str):
    if "list=" in q:
        with yt_dlp.YoutubeDL({"extract_flat": "in_playlist", "quiet": True, "no_warnings": True}) as ydl:
            info = ydl.extract_info(q, download=False)
            return [
                {
                    "id": e.get("id"),
                    "title": e.get("title", "بدون عنوان"),
                    "artist": e.get("uploader", "YouTube"),
                    "duration": "",
                    "thumbnail": f"https://i.ytimg.com/vi/{e.get('id')}/mqdefault.jpg"
                }
                for e in info.get("entries", []) if e.get("id")
            ]
    return run_yt_search(q)[:15]

def get_direct_m4a_url(video_id: str):
    now = time.time()
    with LOCK:
        cached = FAST_URL_CACHE.get(video_id)
        if cached and (now - cached[1]) < 3600:
            return cached[0]
        if video_id in URL_IN_PROGRESS:
            ev = URL_IN_PROGRESS[video_id]
            is_owner = False
        else:
            ev = threading.Event()
            URL_IN_PROGRESS[video_id] = ev
            is_owner = True

    if not is_owner:
        ev.wait(timeout=10)
        cached = FAST_URL_CACHE.get(video_id)
        return cached[0] if cached else None

    try:
        opts = {
            "format": "bestaudio[ext=m4a]/bestaudio",
            "quiet": True,
            "no_warnings": True,
            "noplaylist": True,
            "skip_download": True,
        }
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(f"https://www.youtube.com/watch?v={video_id}", download=False)
            url = info.get("url")
            if url:
                with LOCK:
                    FAST_URL_CACHE[video_id] = (url, time.time())
                    STREAM_META_CACHE[video_id] = {
                        "url": url,
                        "headers": info.get("http_headers", {}),
                        "description": info.get("description", ""),
                    }
                return url
    except Exception:
        pass
    finally:
        with LOCK:
            URL_IN_PROGRESS.pop(video_id, None)
            ev.set()
    return None

@app.post("/prefetch")
def prefetch(req: PrefetchRequest):
    for vid in req.ids:
        if vid not in FAST_URL_CACHE:
            executor.submit(get_direct_m4a_url, vid)
    return {"status": "ok"}

@app.get("/stream/{video_id}")
def stream_audio(video_id: str, quality: str = "high", fallback: int = 0):
    if not fallback:
        url = get_direct_m4a_url(video_id)
        if url:
            return RedirectResponse(url=url, status_code=307)

    import subprocess, sys
    cmd = [
        sys.executable, "-m", "yt_dlp",
        "-f", "bestaudio[ext=m4a]/bestaudio",
        "--no-playlist",
        "--quiet",
        "--no-warnings",
        "-o", "-",
        f"https://www.youtube.com/watch?v={video_id}"
    ]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=65536)

    def gen():
        try:
            while True:
                chunk = proc.stdout.read(32768)
                if not chunk:
                    break
                yield chunk
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.stdout.close()

    return StreamingResponse(gen(), media_type="audio/mp4")

@app.get("/download/{video_id}")
def download_audio(video_id: str, title: str = "song"):
    url = get_direct_m4a_url(video_id)
    meta = STREAM_META_CACHE.get(video_id, {})
    headers = meta.get("headers", {})
    safe_name = re.sub(r'[\/*?:"<>|]', "", title).strip()[:60] or video_id
    encoded_name = quote(f"{safe_name}.m4a")

    if url:
        r = cdn_session.get(url, headers=headers, stream=True, timeout=15)
        if r.ok:
            resp_headers = {
                "Content-Disposition": f'attachment; filename="{video_id}.m4a"; filename*=UTF-8\'\'{encoded_name}'
            }
            if r.headers.get("Content-Length"):
                resp_headers["Content-Length"] = r.headers["Content-Length"]

            def gen_url():
                try:
                    for chunk in r.iter_content(chunk_size=32768):
                        if chunk:
                            yield chunk
                finally:
                    r.close()

            return StreamingResponse(gen_url(), media_type="audio/mp4", headers=resp_headers)
        r.close()

    import subprocess, sys
    cmd = [
        sys.executable, "-m", "yt_dlp",
        "-f", "bestaudio[ext=m4a]/bestaudio",
        "--no-playlist",
        "--quiet",
        "--no-warnings",
        "-o", "-",
        f"https://www.youtube.com/watch?v={video_id}"
    ]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=65536)
    resp_headers = {
        "Content-Disposition": f'attachment; filename="{video_id}.m4a"; filename*=UTF-8\'\'{encoded_name}'
    }

    def gen_proc():
        try:
            while True:
                chunk = proc.stdout.read(32768)
                if not chunk:
                    break
                yield chunk
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.stdout.close()

    return StreamingResponse(gen_proc(), media_type="audio/mp4", headers=resp_headers)

def clean_lyrics_text(desc: str) -> str:
    if not desc:
        return ""
    lines = []
    for line in desc.splitlines():
        s = line.strip()
        if not s or "http://" in s or "https://" in s or s.startswith("#"):
            continue
        lines.append(s)
    return "\n".join(lines) if len(lines) >= 6 else ""

@app.get("/lyrics/{video_id}")
def get_lyrics(video_id: str, title: str = ""):
    if video_id in LYRICS_CACHE:
        return {"lyrics": LYRICS_CACHE[video_id]}

    cached = STREAM_META_CACHE.get(video_id)
    if cached and cached.get("description"):
        text = clean_lyrics_text(cached["description"])
        if text:
            LYRICS_CACHE[video_id] = text
            return {"lyrics": text}

    clean_title = re.sub(r'\(.*?\)|\[.*?\]|Official.*|Audio|Video|Lyric.*', '', title, flags=re.IGNORECASE).strip()
    if clean_title:
        hits = run_yt_search(f"{clean_title} كلمات lyrics")
        for hit in hits[:2]:
            get_direct_m4a_url(hit["id"])
            info = STREAM_META_CACHE.get(hit["id"])
            if info and info.get("description"):
                text = clean_lyrics_text(info["description"])
                if text:
                    LYRICS_CACHE[video_id] = text
                    return {"lyrics": text}

    return {"lyrics": "لم يتم العثور على كلمات مكتوبة لهذا المقطع."}
