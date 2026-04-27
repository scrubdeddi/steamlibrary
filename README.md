# 🎮 steamlibrary

Steam Library Analyzer - Entdecke den wahren Wert deiner Steam Bibliothek!

## 🌟 Features

- 💰 Library Value Calculator
- 🎮 Vibe Checker
- 🏆 Achievements Tracker
- 📊 Leaderboards
- 👥 Follower System
- 🔒 Steam OpenID Login

## 🚀 Quick Start

### Windows (Easiest)
Doppelklick auf `START.bat` - fertig! ✅

### Manual
```bash
pip install -r requirements.txt
python server.py
```

Open: http://localhost:5000

## 🔒 Setup

1. Erstelle `.env` Datei:
```
STEAM_API_KEY=your-key-here
SECRET_KEY=your-secret-key
```

2. Get Steam API Key: https://steamcommunity.com/dev/apikey

## 📁 Structure

```
steamlibrary/
├── server.py            # Flask Backend
├── index.html           # Landing Page
├── datenschutz.html     # Privacy Policy
├── impressum.html       # Impressum
├── agb.html             # AGB
├── requirements.txt     # Dependencies
├── .env                 # Secrets (NOT on GitHub!)
├── .gitignore           # Git Config
├── leaderboard.db       # Database
└── START.bat            # Windows Quick Start
```

## 📋 Legal

- Privacy: `/datenschutz.html`
- Impressum: `/impressum.html`
- Terms: `/agb.html`

## ⚠️ Disclaimer

This is a non-commercial hobby project. NO WARRANTIES of any kind.
Not affiliated with Valve Corporation.

## 👨‍💻 Team

- Maxim (scrubdeddi)
- Domi

## 📧 Contact

steamlibrary@mail.de

---

Made in Germany 🇩🇪
