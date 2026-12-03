import os
import json
import requests
from datetime import datetime, timezone, timedelta
from google import genai

# 1. 設定金鑰（建議透過環境變數管理）
MOENV_API_KEY = os.environ["MOENV_API_KEY"]
GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]

# 2. 擷取環境部全台即時 AQI 數據
def fetch_aqi_data():
    api_key = MOENV_API_KEY.strip()
    url = "https://data.moenv.gov.tw/api/v2/aqx_p_432"
    params = {
        "api_key": api_key,
        "limit": 1000,
        "format": "json"
    }
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
    }
    
    resp = requests.get(url, params=params, headers=headers, timeout=30)
    resp.raise_for_status()
    
    try:
        raw_data = resp.json()
        records = raw_data if isinstance(raw_data, list) else raw_data.get("records", [])
    except Exception:
        raise RuntimeError(f"環境部 API 回傳異常 (狀態碼 {resp.status_code})，實際內容：{resp.text[:300]}")
    
    stations = []
    for r in records:
        if r.get("aqi") and r.get("latitude") and r.get("longitude"):
            try:
                stations.append({
                    "site": r["sitename"],
                    "county": r["county"],
                    "aqi": int(r["aqi"]),
                    "pm25": r.get("pm2.5", "N/A"),
                    "status": r.get("status", ""),
                    "pollutant": r.get("pollutant", ""),
                    "lat": float(r["latitude"]),
                    "lon": float(r["longitude"])
                })
            except ValueError:
                continue
    return stations

# 3. 呼叫 Gemini 產出四段式分析（HTML 片段）
def generate_ai_analysis(stations):
    client = genai.Client(api_key=GEMINI_API_KEY)
    summary_data = [
        f"{s['county']}{s['site']}: AQI {s['aqi']} (PM2.5: {s['pm25']}, {s['status']})"
        for s in sorted(stations, key=lambda x: x["aqi"], reverse=True)
    ]
    
    prompt = f"""
    請根據以下台灣即時空氣品質監測數據，產出簡潔專業的繁體中文分析報告。
    請嚴格輸出為純 HTML 片段（不要包含 markdown 標記或 ```html），結構如下：
    <h3>1. 整體概況</h3><p>...</p>
    <h3>2. 污染特性</h3><p>...</p>
    <h3>3. 區域重點</h3><ul><li><strong>縣市（測站）</strong>：...</li></ul>
    <h3>4. 健康建議</h3><ul><li><strong>一般民眾</strong>：...</li><li><strong>敏感族群</strong>：...</li></ul>

    即時數據：
    {chr(10).join(summary_data)}
    """
    
    model_name = "gemini-3.1-flash-lite"
    response = client.models.generate_content(model=model_name, contents=prompt)
    return response.text.strip(), model_name

# 4. 渲染與附圖一致的雙欄 + Leaflet 地圖 HTML
def build_html(analysis_html, stations, model_name):
    tw_tz = timezone(timedelta(hours=8))
    now_str = datetime.now(tw_tz).strftime("%Y年%m月%d日 %H:%M")
    stations_json = json.dumps(stations, ensure_ascii=False)

    html = f"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>台灣空氣品質 AI 分析報告</title>
  <link rel="stylesheet" href="[https://unpkg.com/leaflet@1.9.4/dist/leaflet.css](https://unpkg.com/leaflet@1.9.4/dist/leaflet.css)" />
  <style>
    body {{ font-family: "Noto Sans TC", sans-serif; margin: 0; padding: 32px; background: #fff; color: #222; }}
    .header {{ border-bottom: 1px solid #eee; padding-bottom: 12px; margin-bottom: 24px; }}
    .header h1 {{ margin: 0 0 8px 0; font-size: 26px; }}
    .meta {{ color: #666; font-size: 14px; }}
    .container {{ display: grid; grid-template-columns: 1.2fr 1fr; gap: 32px; align-items: start; }}
    .report h3 {{ font-size: 16px; margin: 20px 0 8px 0; }}
    .report p, .report li {{ font-size: 15px; line-height: 1.7; color: #333; }}
    #map {{ height: 560px; border-radius: 8px; border: 1px solid #e5e7eb; }}
    .legend {{ background: white; padding: 10px 14px; border-radius: 6px; box-shadow: 0 1px 4px rgba(0,0,0,0.2); font-size: 13px; line-height: 1.8; }}
    .dot {{ display: inline-block; width: 10px; height: 10px; border-radius: 50%; margin-right: 6px; }}
    @media (max-width: 900px) {{ .container {{ grid-template-columns: 1fr; }} }}
  </style>
</head>
<body>
  <div class="header">
    <h1>台灣空氣品質 AI 分析報告</h1>
    <div class="meta">生成時間：{now_str} | AI 模型：{model_name}</div>
  </div>
  <div class="container">
    <div class="report">{analysis_html}</div>
    <div id="map"></div>
  </div>

  <script src="[https://unpkg.com/leaflet@1.9.4/dist/leaflet.js](https://unpkg.com/leaflet@1.9.4/dist/leaflet.js)"></script>
  <script>
    const stations = {stations_json};
    const map = L.map('map', {{ zoomControl: false }}).setView([23.7, 121.0], 7);
    L.tileLayer('https://{{s}}[.basemaps.cartocdn.com/light_nolabels/](https://.basemaps.cartocdn.com/light_nolabels/){{z}}/{{x}}/{{y}}{{r}}.png', {{
      attribution: '&copy; OSM &copy; CARTO'
    }}).addTo(map);

    function getColor(aqi) {{
      if (aqi <= 50) return '#22c55e';
      if (aqi <= 100) return '#facc15';
      if (aqi <= 150) return '#f97316';
      return '#ef4444';
    }}

    stations.forEach(s => {{
      L.circleMarker([s.lat, s.lon], {{
        radius: 6, fillColor: getColor(s.aqi), color: '#fff', weight: 1.5, fillOpacity: 0.9
      }}).bindPopup(`<b>${{s.county}} ${{s.site}}</b><br>AQI: ${{s.aqi}} (${{s.status}})<br>PM2.5: ${{s.pm25}}`).addTo(map);
    }});

    const legend = L.control({{ position: 'bottomleft' }});
    legend.onAdd = function() {{
      const div = L.DomUtil.create('div', 'legend');
      div.innerHTML = `
        <div><span class="dot" style="background:#22c55e"></span>良好 ≤50</div>
        <div><span class="dot" style="background:#facc15"></span>普通 51-100</div>
        <div><span class="dot" style="background:#f97316"></span>敏感 101-150</div>
        <div><span class="dot" style="background:#ef4444"></span>不健康 >150</div>
      `;
      return div;
    }};
    legend.addTo(map);
  </script>
</body>
</html>"""
    with open("index.html", "w", encoding="utf-8") as f:
        f.write(html)

if __name__ == "__main__":
    data = fetch_aqi_data()
    analysis, model = generate_ai_analysis(data)
    build_html(analysis, data, model)
