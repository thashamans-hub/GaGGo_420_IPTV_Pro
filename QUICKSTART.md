# IPTV Pro - Quick Start Guide

## 🚀 Getting Started in 3 Steps

### Step 1: Launch the Application

Run one of these commands:

```bash
python app_entry.py
```

or double-click:

```
IPTV_Pro_Launcher.bat
```

---

### Step 2: Import a Playlist

When the application starts, you can:

1. **Import a playlist file** (M3U/XML):
   - Menu → File → Import Playlist
   - Select your `.m3u` or `.xml` file
   
2. **Or import from URL**:
   - Menu → File → Add Playlist Source
   - Paste the stream URL

---

### Step 3: Start Watching!

- Browse channels by category/group
- Mark your favorites (click star icon)
- Watch content with hardware-accelerated playback

---

## 📚 Features Overview

### What You Get Right Away

✅ **Instant channel browsing** - Sorted by category or group  
✅ **Hardware acceleration** - NVIDIA RTX 2080 Ti optimization  
✅ **Fast switching** - Near-instant channel changes  
✅ **EPG integration** - Program guides for supported streams  
✅ **Favorites management** - Your favorite channels on a dedicated page  
✅ **Watch history** - Track what you've watched  
✅ **Background updates** - Playlists refresh automatically every 10 minutes  

---

## ⚙️ Performance Features (Your RTX 2080 Ti)

The application automatically uses:

- **NVIDIA NVDEC** for hardware decoding of HEVC/H.264 streams
- **NVENC** for encoding if needed
- **CUDA cores** for additional video processing when beneficial
- **Adaptive buffer** - Up to 50GB based on available RAM

You'll get:
- Smooth 1080p playback even with many tabs open
- 4K playback when source material supports it
- Minimal rebuffering
- Fast startup times

---

## 🛡️ Security Features

Built-in protections:

- HTTPS certificate verification enabled
- Malicious URL pattern detection and blocking
- Safe file access (no arbitrary reads)
- Input validation for all streams

---

## 🔍 Dashboard & Monitoring

The dashboard shows you:

- Total channels loaded
- Number of favorites
- Active playback info
- CPU/RAM usage
- GPU status (if available)
- Playlist health status

All updated in real-time!

---

## 📂 Recommended Configuration Files

### `iptv_player/config.json`
Performance settings (created automatically):
```json
{
  "playback": {
    "max_buffer_size_mb": 50,
    "hardware_decoding": true,
    "nvidia_nvdec_enabled": true
  },
  "network": {
    "concurrent_downloads": 4
  }
}
```

### `iptv_player/channels.json`
Cached channel list (auto-updates)

---

## 🆘 Quick Troubleshooting

**No channels showing?**
- Check playlist URL is valid and accessible
- Look for SSL certificate warnings in console

**Playback buffering?**
- Reduce concurrent downloads in config.json
- Check RAM/CPU usage in dashboard

**GPU not detected?**
- Ensure NVIDIA drivers are up-to-date
- Restart computer after driver updates

---

## 📞 Need Help?

Check logs at: `iptv_player/app.log`

Common issues and solutions are documented in the main README files.

---

## 🎉 Enjoy Your IPTV Experience!

Your professional IPTV player is ready to go. Start watching!
