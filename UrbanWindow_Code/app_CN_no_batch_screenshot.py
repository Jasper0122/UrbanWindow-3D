# app_CN_no_batch_screenshot.py — 裁剪模式 + LOD1 外推（无批量截图工具）
# app_CN_no_batch_screenshot.py — 裁剪模式 + LOD1 外推（无批量截图工具）
# 运行：pip install flask && python app_CN_no_batch_screenshot.py
# 功能：1) 裁剪模式：GeoJSON 多边形裁剪 3D Tiles 和地形
#      2) LOD1 模式：单楼 Footprint 点贴合 + LOD1 外推

import os
import re
import base64
import json
import mimetypes
from flask import Flask, Response, send_from_directory, request, jsonify

app = Flask(__name__)

# ====== 必填：Cesium Ion Token 列表（自动轮换，一个不行换下一个）======
ION_TOKENS = [
    "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJqdGkiOiI1ZDUwY2VhNC05OTBiLTQyZjctOWU2Yi00YThmYjBmMzAzNzEiLCJpZCI6MzM5OTA0LCJpYXQiOjE3NTk3MTMzMTR9.UkPgJ9JcWKK_kjIcdU2DmlqZKbYK72wECyUR9FyquLE",
    "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJqdGkiOiJlNTMzNWNmZi05M2UyLTQ5OTYtYWRkZi02YzViZDgzMzQ0ODkiLCJpZCI6Mzg5MzMzLCJpYXQiOjE3NzA3NTcwMjB9._JG23tARaP0oLcyeQDsGsxUOjQ3tPzVtetbYXOVIqVc",
    "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJqdGkiOiIwM2YzNTM5ZS03YzViLTQzOTktYWFkMC1hOTk2NTJjZmY4ZWUiLCJpZCI6Mzg5MzM4LCJpYXQiOjE3NzA3NTc4ODB9.xcxyzyTKtPGMOEG7orczvb_p6IxB0TC83Fm5XMBdwBE",
]
ION_TOKEN = ION_TOKENS[0]  # 默认使用第一个，前端会自动轮换
GOOGLE_TILES_ION_ASSET_ID = 2275207  # Google Photorealistic 3D Tiles (公开)

# 可选演示数据（如与 app.py 同目录存在，就能一键加载）
SAMPLE_NAME = "single_building_with_viewpoints.geojson"
HAS_SAMPLE = os.path.exists(os.path.join(os.path.dirname(__file__), SAMPLE_NAME))

HTML = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <title>Clipping Mode + LOD1 Extrusion</title>
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <link href="https://cesium.com/downloads/cesiumjs/releases/1.134/Build/Cesium/Widgets/widgets.css" rel="stylesheet">
  <script src="https://cesium.com/downloads/cesiumjs/releases/1.134/Build/Cesium/Cesium.js"></script>
  <style>
    html,body{{width:100%;height:100%;margin:0;padding:0;overflow:hidden;background:#0b1e3a;font-family:system-ui,-apple-system,Segoe UI,Roboto,PingFang SC,Microsoft Yahei,sans-serif}}
    
    /* 主容器布局 */
    .main-container{{display:flex;width:100%;height:100vh;gap:20px;padding:20px;box-sizing:border-box}}
    
    /* 控制面板区域 */
    .control-panel{{width:400px;background:#fff;border-radius:12px;padding:20px;box-shadow:0 8px 24px rgba(0,0,0,.18);overflow-y:auto;max-height:calc(100vh - 40px)}}
    
    /* 3D显示区域 */
    .display-area{{flex:1;background:#000;border-radius:12px;overflow:hidden;position:relative;min-width:900px;min-height:900px}}
    #cesiumContainer{{width:100%;height:100%;border-radius:12px}}
    
    /* 控制面板样式 */
    .section{{margin-bottom:20px;padding:15px;background:#f8f9fa;border-radius:8px;border-left:4px solid #254eda}}
    .section-title{{font-weight:bold;margin-bottom:10px;color:#254eda;font-size:14px}}
    
    .row{{margin:8px 0;display:flex;gap:8px;flex-wrap:wrap;align-items:center}}
    .badge{{background:#eef3ff;color:#254eda;padding:3px 8px;border-radius:6px;font-size:12px;font-weight:500}}
    .muted{{color:#666;font-size:12px}}
    
    button,input[type=number],input[type=file],select{{font-size:13px;padding:8px 12px;border:1px solid #ddd;border-radius:6px;background:#fff;cursor:pointer;transition:all 0.2s}}
    button:hover{{background:#f0f8ff;border-color:#254eda}}
    button:active{{transform:translateY(1px)}}
    
    input[type=file]{{padding:6px}}
    input[type=number]{{width:80px;text-align:center}}
    select{{min-width:120px}}
    
    .sep{{border:none;border-top:1px dashed #ddd;margin:12px 0}}
    
    /* 按钮组样式 */
    .button-group{{display:flex;gap:6px;flex-wrap:wrap}}
    .button-group button{{flex:1;min-width:80px}}
    
    /* 状态指示器 */
    .status-indicator{{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:6px}}
    .status-active{{background:#28a745}}
    .status-inactive{{background:#dc3545}}
    
    /* 批量进度条 */
    .batch-progress-wrap{{margin:10px 0;display:none}}
    .batch-progress-wrap.active{{display:block}}
    .batch-progress-bar{{height:12px;background:#e0e0e0;border-radius:6px;overflow:hidden;margin:6px 0}}
    .batch-progress-fill{{height:100%;background:linear-gradient(90deg,#254eda,#5b7cfa);border-radius:6px;transition:width 0.2s;width:0%}}
    .batch-progress-text{{font-size:12px;color:#333;word-break:break-all}}
    
    /* 响应式设计 */
    @media (max-width: 1400px) {{
      .main-container{{flex-direction:column;height:auto}}
      .control-panel{{width:100%;max-height:none}}
      .display-area{{min-height:600px}}
    }}
  </style>
</head>
<body>
  <div class="main-container">
    <!-- 控制面板区域 -->
    <div class="control-panel">
      <div class="section">
        <div class="section-title">🗂️ Clipping Mode + 🏗️ LOD1 Extrusion</div>

        <!-- File loading: select file or enter path (relative to project directory) -->
        <div class="row">
          <label>GeoJSON File:</label>
          <input id="geojsonFile" type="file" accept=".json,.geojson" />
        </div>
        <div class="row">
          <label>Or Path:</label>
          <input id="geojsonPath" type="text" placeholder="Relative path, e.g. individual_buildings/5411078.geojson" style="flex:1;min-width:200px" />
        </div>
        <div class="row">
          <label>Folder Path:</label>
          <input id="geojsonFolderPath" type="text" placeholder="Relative path, e.g. individual_buildings" style="flex:1;min-width:200px" />
        </div>
        <div class="button-group">
          <button id="loadGeoJSON">Load & Clip</button>
          <button id="batchAuto">Batch Auto: Screenshot all JSONs in folder</button>
          <button id="batchClearDone" title="Clear completed records for this folder, batch will restart from beginning">Clear Records</button>
          {"<button id='loadSample'>Load Sample</button>" if HAS_SAMPLE else ""}
        </div>
        <div id="batchProgressWrap" class="batch-progress-wrap">
          <div class="batch-progress-bar"><div id="batchProgressFill" class="batch-progress-fill"></div></div>
          <div id="batchProgressText" class="batch-progress-text">--</div>
        </div>
        {"<div class='row'><span class='muted'>Sample file: "+SAMPLE_NAME+"</span></div>" if HAS_SAMPLE else ""}
      </div>

      <!-- Base Layer Control -->
      <div class="section">
        <div class="section-title">🗺️ Base Layer Control</div>
        <div class="row">
          <label for="baselayer">Layer Type:</label>
          <select id="baselayer">
            <option value="tiles">Google 3D Tiles</option>
            <option value="terrain">Terrain</option>
          </select>
        </div>
        <div class="row">
          <label><input id="enableClipping" type="checkbox" checked /> <span class="status-indicator status-active"></span>Enable Clipping</label>
          <label><input id="inverseClipping" type="checkbox" /> Inverse Clipping</label>
        </div>
        <div class="button-group">
          <button id="clearClipping">Clear Clipping</button>
          <button id="force3DTilesMode">Force 3D Mode</button>
        </div>
        <div class="row">
          <span class="muted" id="tilesetStatusLabel">3D Tiles Status:</span>
          <span class="badge" id="tilesetStatus">--</span>
        </div>
      </div>

      <!-- Viewpoint Functions -->
      <div class="section">
        <div class="section-title">📷 Viewpoint Functions</div>
        <div class="button-group">
          <button id="generateViewpoints">Generate Viewpoints</button>
          <button id="loadViewpoints">Load Viewpoints</button>
        </div>
        <div class="button-group">
          <button id="nextViewpoint">Next View</button>
          <button id="screenshotAndNext">Screenshot & Next</button>
          <button id="stopMonitoring">Stop Monitoring</button>
        </div>
        <div class="button-group">
          <button id="autoRun">Auto: Load→Top→Wait 3D Ready→Screenshot All</button>
          <button id="stopAuto">Stop Auto</button>
        </div>
      </div>

      <!-- Camera Control -->
      <div class="section">
        <div class="section-title">📹 Camera Control</div>
        <div class="button-group">
          <button id="viewTop">Top View</button>
          <button id="viewAngle">Angle View</button>
          <button id="viewLow">Low View</button>
        </div>
        <div class="button-group">
          <button id="viewGround3m">Ground+3m</button>
          <button id="resetCam">Reset Camera</button>
        </div>
      </div>

    </div>

    <!-- 3D Display Area -->
    <div class="display-area">
      <div id="cesiumContainer"></div>
    </div>
  </div>

  <script>
    // Token 轮换机制：多个 Token，一个不行自动换下一个
    const ION_TOKENS = {json.dumps(ION_TOKENS)};
    let currentTokenIndex = 0;
    function getCurrentToken() {{ return ION_TOKENS[currentTokenIndex]; }}
    function switchToNextToken() {{
      const oldIndex = currentTokenIndex;
      currentTokenIndex = (currentTokenIndex + 1) % ION_TOKENS.length;
      Cesium.Ion.defaultAccessToken = ION_TOKENS[currentTokenIndex];
      console.log('🔄 Token switched: #' + oldIndex + ' -> #' + currentTokenIndex + ' (total ' + ION_TOKENS.length + ')');
      return currentTokenIndex !== 0; // 返回 false 表示已经轮完一圈
    }}
    Cesium.Ion.defaultAccessToken = ION_TOKENS[0];

    // 初始化 Viewer
    let viewer = null;
    let worldTileset = null;
    let currentGeoJSON = null; // 存储当前加载的 GeoJSON
    let currentPreDetectedHeights = null; // 存储预先检测的高度结果
    
    try {{
      // ✅ Sandcastle 默认风格：保持 Cesium 官方示例的轻量配置
      viewer = new Cesium.Viewer('cesiumContainer', {{
        animation: false,
        timeline: false,
        geocoder: false,
        homeButton: false,
        sceneModePicker: false,
        baseLayerPicker: false,
        navigationHelpButton: false,
        infoBox: false,
        selectionIndicator: false,
        requestRenderMode: false,
        maximumRenderTimeChange: Infinity,
        terrain: Cesium.Terrain.fromWorldTerrain(),
        contextOptions: {{
          requestWebgl2: true,
          alpha: false,
          depth: true,
          antialias: true,
          failIfMajorPerformanceCaveat: false,
          preserveDrawingBuffer: true
        }}
      }});
      
      viewer.scene.globe.show = true;
      viewer.scene.requestRender();
      
      // 日间高质量渲染设置（同步 app copy 4.py）
      viewer.scene.globe.enableLighting = true;
      viewer.scene.globe.dynamicAtmosphereLighting = true;
      viewer.scene.globe.atmosphereLightIntensity = 1.2;
      viewer.scene.globe.showGroundAtmosphere = true;
      viewer.scene.globe.atmosphereMieCoefficient = new Cesium.Cartesian3(21.0e-6, 21.0e-6, 21.0e-6);
      viewer.scene.globe.atmosphereRayleighCoefficient = new Cesium.Cartesian3(5.5e-6, 13.0e-6, 28.4e-6);
      viewer.scene.globe.shadows = Cesium.ShadowMode.RECEIVE_ONLY;
      viewer.scene.globe.depthTestAgainstTerrain = true;
      viewer.scene.fog.enabled = false;
      viewer.scene.skyAtmosphere.show = true;
      viewer.scene.sun.show = true;
      viewer.scene.moon.show = true;
      viewer.scene.skyBox.show = true;
      viewer.scene.postProcessStages.fxaa.enabled = true;
      viewer.scene.postProcessStages.bloom.enabled = false;
      viewer.scene.postProcessStages.ambientOcclusion.enabled = false;
      viewer.scene.light = new Cesium.SunLight();
      
      // 固定在当地当天的中午 12 点，保持白天光照
      const todayNoon = new Date();
      todayNoon.setHours(12, 0, 0, 0);
      const noonJulian = Cesium.JulianDate.fromDate(todayNoon);
      viewer.clock.startTime = noonJulian.clone();
      viewer.clock.stopTime = noonJulian.clone();
      viewer.clock.currentTime = noonJulian.clone();
      viewer.clock.clockRange = Cesium.ClockRange.CLAMPED;
      viewer.clock.shouldAnimate = false;
      viewer.clock.canAnimate = false;
      
      // 使用高质量方式加载 Google Photorealistic 3D Tiles（带 Token 轮换）
      async function loadGoogleTilesHighQuality() {{
        for (let attempt = 0; attempt < ION_TOKENS.length; attempt++) {{
          try {{
            console.log('🔑 Trying Token #' + currentTokenIndex + ' (attempt ' + (attempt + 1) + '/' + ION_TOKENS.length + ')');
            const tileset = await Cesium.Cesium3DTileset.fromIonAssetId(
              {GOOGLE_TILES_ION_ASSET_ID},
              {{
                dynamicScreenSpaceError: true,
                skipLevelOfDetail: true,
                skipScreenSpaceErrorFactor: 16,
                skipLevels: 1,
                baseScreenSpaceError: 1024,
                maximumScreenSpaceError: 8
              }}
            );
            viewer.scene.primitives.add(tileset);
            await tileset.readyPromise;
            viewer.zoomTo(tileset);
            console.log('✅ Google 3D Tiles loaded with Token #' + currentTokenIndex);
            return tileset;
          }} catch (error) {{
            console.warn('⚠️ Token #' + currentTokenIndex + ' failed:', error.message || error);
            if (attempt < ION_TOKENS.length - 1) {{
              switchToNextToken();
            }} else {{
              console.error('❌ All ' + ION_TOKENS.length + ' tokens exhausted, falling back to terrain');
              viewer.scene.globe.show = true;
              return null;
            }}
          }}
        }}
        return null;
      }}
      
      ;(async () => {{
        try {{
          worldTileset = await loadGoogleTilesHighQuality();
          if (worldTileset) {{
            worldTileset.maximumScreenSpaceError = 0.5;
            worldTileset.skipLevelOfDetail = false;
            worldTileset.baseScreenSpaceError = 2048;
            worldTileset.skipScreenSpaceErrorFactor = 16;
            worldTileset.skipLevels = 0;
            worldTileset.immediatelyLoadDesiredLevelOfDetail = true;
            worldTileset.loadSiblings = true;
            worldTileset.showCreditsOnScreen = false;
            
            viewer.scene.camera.changed.addEventListener(() => {{
              const cameraHeight = viewer.camera.positionCartographic.height;
              if (cameraHeight < 500) {{
                worldTileset.maximumScreenSpaceError = 0.3;
              }} else if (cameraHeight < 2000) {{
                worldTileset.maximumScreenSpaceError = 0.5;
              }} else if (cameraHeight < 10000) {{
                worldTileset.maximumScreenSpaceError = 1.0;
              }} else {{
                worldTileset.maximumScreenSpaceError = 2.5;
              }}
            }});
            
            viewer.scene.globe.show = false;
            viewer.scene.globe.depthTestAgainstTerrain = false;
            worldTileset.show = true;
          }} else {{
            viewer.scene.globe.show = true;
          }}
        }} catch (e) {{
          console.warn('⚠️ 3D Tiles loading error, keeping globe visible:', e);
          viewer.scene.globe.show = true;
        }}
        viewer.scene.requestRender();
      }})();
      
    }} catch (error) {{
      console.error('❌ Cesium initialization failed:', error);
      document.getElementById('cesiumContainer').innerHTML = '<div style="color:white;padding:20px;font-size:16px;">❌ Cesium initialization failed: ' + error.message + '</div>';
    }}

    // ================== 组合模式功能 ==================
    function generateLOD1FromCurrentGeoJSON() {{
      if (!currentGeoJSON) {{
        alert('Please load a GeoJSON file for clipping first');
        return;
      }}
      
      // 将当前裁剪的 GeoJSON 转换为 LOD1 模式
      features = Array.isArray(currentGeoJSON.features) ? currentGeoJSON.features : (currentGeoJSON.type === 'Feature' ? [currentGeoJSON] : []);
      idx = 0;
      if (features.length) {{
        renderBuilding(idx, true);
        console.log('✅ Generated LOD1 building blocks, total ' + features.length + ' buildings');
      }} else {{
        alert('No building features found in current GeoJSON');
      }}
    }}

    // ================== 裁剪模式功能 ==================
    function ensureClippingCollections() {{
      if (!viewer.scene.globe.clippingPolygons) {{
        viewer.scene.globe.clippingPolygons = new Cesium.ClippingPolygonCollection();
      }}
      if (worldTileset && !worldTileset.clippingPolygons) {{
        worldTileset.clippingPolygons = new Cesium.ClippingPolygonCollection();
      }}
    }}

    const R = 6378137.0; // Web Mercator 半径
    function isLikelyMercatorMeters(ring) {{
      for (let i = 0; i < ring.length; i += Math.max(1, Math.floor(ring.length/5))) {{
        const p = ring[i];
        if (!p || p.length < 2) continue;
        const x = Number(p[0]), y = Number(p[1]);
        if (Math.abs(x) > 180 || Math.abs(y) > 90) return true;
      }}
      return false;
    }}
    
    function mercatorToLonLat(x, y) {{
      const lon = (x / R) * 180 / Math.PI;
      const lat = (2 * Math.atan(Math.exp(y / R)) - Math.PI/2) * 180 / Math.PI;
      return [lon, lat];
    }}
    
    function normalizeRingToDegrees(ring) {{
      if (!ring || !ring.length) return [];
      const inMerc = isLikelyMercatorMeters(ring);
      const out = [];
      for (const pt of ring) {{
        if (!pt || pt.length < 2) continue;
        const a = Number(pt[0]), b = Number(pt[1]);
        if (!isFinite(a) || !isFinite(b)) continue;
        if (inMerc) {{
          const [lon, lat] = mercatorToLonLat(a, b);
          out.push(lon, lat);
        }} else {{
          out.push(a, b);
        }}
      }}
      return out;
    }}

    function extractAllRings(geojson) {{
      const rings = [];
      if (!geojson) return rings;
      if (geojson.type === "FeatureCollection" && Array.isArray(geojson.features)) {{
        for (const ft of geojson.features) {{
          const geom = ft.geometry;
          if (geom && geom.type === "Polygon") {{
            if (Array.isArray(geom.coordinates) && geom.coordinates.length) rings.push(geom.coordinates[0]);
          }} else if (geom && geom.type === "MultiPolygon") {{
            for (const poly of geom.coordinates) if (Array.isArray(poly) && poly.length) rings.push(poly[0]);
          }}
        }}
      }} else if (geojson.type === "Feature") {{
        const geom = geojson.geometry;
        if (geom && geom.type === "Polygon") {{
          if (Array.isArray(geom.coordinates) && geom.coordinates.length) rings.push(geom.coordinates[0]);
        }} else if (geom && geom.type === "MultiPolygon") {{
          for (const poly of geom.coordinates) if (Array.isArray(poly) && poly.length) rings.push(poly[0]);
        }}
      }}
      return rings;
    }}

    // 新增：预先检测高度（在裁剪之前）- 使用官方clampToHeightMostDetailed方法
    async function detectHeightsBeforeClipping(rings) {{
      console.log('🔍 Starting height pre-detection (using official clampToHeightMostDetailed method)...');
      const heightResults = [];
      
      for (let ringIndex = 0; ringIndex < rings.length; ringIndex++) {{
        const ring = rings[ringIndex];
        const degArr = normalizeRingToDegrees(ring);
        if (degArr.length < 6) continue;
        
        // 准备所有顶点坐标
        const cartesians = [];
        for (let i = 0; i < degArr.length; i += 2) {{
          const lon = degArr[i];
          const lat = degArr[i + 1];
          const p = Cesium.Cartesian3.fromDegrees(lon, lat);
          cartesians.push(p);
        }}
        
        try {{
          // 强制确保3D Tiles模式
          viewer.scene.globe.show = false;
          if (worldTileset) {{
            worldTileset.show = true;
          }}
          
          console.log('🎯 Forcing 3D Tiles mode, using scene.clampToHeightMostDetailed() to detect ' + cartesians.length + ' vertices');
          console.log('  - worldTileset exists:', !!worldTileset);
          console.log('  - worldTileset.show:', worldTileset ? worldTileset.show : 'N/A');
          console.log('  - globe.show:', viewer.scene.globe.show);
          console.log('  - clampToHeightSupported:', viewer.scene.clampToHeightSupported);
          
          // 检查浏览器支持
          if (!viewer.scene.clampToHeightSupported) {{
            console.warn('⚠️ Browser does not support clampToHeightMostDetailed');
            const ringHeights = new Array(Math.floor(degArr.length / 2)).fill(0);
            heightResults.push(ringHeights);
            return;
          }}
          
          // 使用官方方法批量贴合到3D Tiles表面（学习示例代码）
          const clampedCartesians = await viewer.scene.clampToHeightMostDetailed(cartesians);
          console.log('✅ Successfully obtained ' + clampedCartesians.length + ' clamped points');
          
          // 提取所有高度
          const heights = [];
          for (let i = 0; i < clampedCartesians.length; i++) {{
            const clampedPoint = clampedCartesians[i];
            if (clampedPoint) {{
              const height = Cesium.Cartographic.fromCartesian(clampedPoint).height;
              heights.push(height);
              console.log('Vertex ' + i + ' height: ' + height.toFixed(2) + 'm');
            }} else {{
              console.warn('Vertex ' + i + ' clamping failed');
              heights.push(0);
            }}
          }}
          
          // 🎯 关键：找到最低点作为底部高度
          const validHeights = heights.filter(h => h > -1000 && h < 10000);
          if (validHeights.length === 0) {{
            console.warn('⚠️ No valid height values');
            const ringHeights = new Array(Math.floor(degArr.length / 2)).fill(0);
            heightResults.push(ringHeights);
            return;
          }}
          
          const minHeight = Math.min(...validHeights);
          const maxHeight = Math.max(...validHeights);
          console.log('📊 Height range detected: min=' + minHeight.toFixed(2) + 'm, max=' + maxHeight.toFixed(2) + 'm');
          console.log('📊 Valid height count: ' + validHeights.length + '/' + heights.length);
          
          // 所有点都使用最低高度作为基准（底部对齐）
          const ringHeights = heights.map(() => minHeight);
          heightResults.push(ringHeights);
          
          console.log('✅ All vertices aligned to minimum height: ' + minHeight.toFixed(2) + 'm');
          
        }} catch (e) {{
          console.warn('⚠️ Height detection failed:', e);
          // 如果失败，使用默认高度
          const ringHeights = new Array(Math.floor(degArr.length / 2)).fill(0);
          heightResults.push(ringHeights);
        }}
      }}
      
      console.log('✅ Height detection completed, detected ' + heightResults.length + ' rings');
      return heightResults;
    }}

    function applyFootprintClippingFromRings(rings, geojsonData) {{
      if (!rings.length) {{
        console.warn("No polygon outer ring parsed from GeoJSON.");
        return;
      }}
      
      // 立即设置 currentGeoJSON，确保 getActiveBuildingInfo() 能获取到正确的建筑信息
      currentGeoJSON = geojsonData;
      
      // 先检测高度，再应用裁剪
      detectHeightsBeforeClipping(rings).then(heightResults => {{
        console.log('📊 Applying clipping with pre-detected height results');
        
      ensureClippingCollections();
      viewer.scene.globe.clippingPolygons.removeAll();
      if (worldTileset && worldTileset.clippingPolygons) worldTileset.clippingPolygons.removeAll();

      let mergedDegArray = [];
      for (const ring of rings) {{
        const degArr = normalizeRingToDegrees(ring);
        if (degArr.length < 6) continue;
        const positions = Cesium.Cartesian3.fromDegreesArray(degArr);
        viewer.scene.globe.clippingPolygons.add(new Cesium.ClippingPolygon({{ positions }}));
        if (worldTileset && worldTileset.clippingPolygons)
          worldTileset.clippingPolygons.add(new Cesium.ClippingPolygon({{ positions }}));
        mergedDegArray = mergedDegArray.concat(degArr);
      }}
      
      // 启用裁剪
      viewer.scene.globe.clippingPolygons.enabled = true;
      if (worldTileset && worldTileset.clippingPolygons) {{
        worldTileset.clippingPolygons.enabled = true;
      }}
      
        // 保存预先检测的高度结果（currentGeoJSON 已在函数开始处设置）
        currentPreDetectedHeights = heightResults; // 保存预先检测的高度
      
      // 飞到裁剪区域，初始视角设为俯视
      if (mergedDegArray.length >= 6) {{
        let minLon = 180, maxLon = -180, minLat = 90, maxLat = -90;
        for (let i = 0; i < mergedDegArray.length; i += 2) {{
          const lon = mergedDegArray[i], lat = mergedDegArray[i + 1];
          minLon = Math.min(minLon, lon);
          maxLon = Math.max(maxLon, lon);
          minLat = Math.min(minLat, lat);
          maxLat = Math.max(maxLat, lat);
        }}
        const centerLon = (minLon + maxLon) / 2, centerLat = (minLat + maxLat) / 2;
        viewer.camera.flyTo({{
          destination: Cesium.Cartesian3.fromDegrees(centerLon, centerLat, 200),
          orientation: {{
            heading: 0,
            pitch: Cesium.Math.toRadians(-90),
            roll: 0.0,
          }},
          duration: 1.2,
        }});
      }}
      }});
    }}

    // ================== LOD1 模式功能 ==================
    const Rm = 6378137.0;
    function isLikelyMercatorMetersLOD1(coords){{
      if (!Array.isArray(coords) || !coords.length) return false;
      const v = Array.isArray(coords[0]) ? coords[0] : [coords[0].x, coords[0].y];
      return Math.abs(v[0])>180 || Math.abs(v[1])>85;
    }}
    function lonLatToMercator(lon,lat){{ return [Rm*lon*Math.PI/180, Rm*Math.log(Math.tan(Math.PI/4 + (lat*Math.PI/180)/2))]; }}
    function mercatorToLonLatLOD1(x,y){{ const lon=(x/Rm)*180/Math.PI; const lat=(2*Math.atan(Math.exp(y/Rm))-Math.PI/2)*180/Math.PI; return [lon,lat]; }}
    function toDegreesRing(ring){{
      if(!ring||ring.length<3) return null;
      let out;
      if(isLikelyMercatorMetersLOD1(ring)) out = ring.map(([x,y])=>mercatorToLonLatLOD1(x,y));
      else out = ring.map(([lon,lat])=>[lon,lat]);
      if(out[0][0]!==out[out.length-1][0] || out[0][1]!==out[out.length-1][1]) out.push(out[0]);
      return out;
    }}
    function getOuterRing(ft){{
      const g = ft && ft.geometry; if(!g) return null;
      if(g.type==='Polygon') return g.coordinates && g.coordinates[0];
      if(g.type==='MultiPolygon') return g.coordinates && g.coordinates[0] && g.coordinates[0][0];
      return null;
    }}

    function outwardENUFromRing(ringDeg, idx){{
      const n = ringDeg.length-1; const cur=ringDeg[idx];
      const next=ringDeg[(idx+1)%n]; const prev=ringDeg[(idx-1+n)%n];
      const toNext=[next[0]-cur[0], next[1]-cur[1]]; const toPrev=[cur[0]-prev[0], cur[1]-prev[1]];
      const ln=Math.hypot(toNext[0],toNext[1])||1, lp=Math.hypot(toPrev[0],toPrev[1])||1;
      toNext[0]/=ln; toNext[1]/=ln; toPrev[0]/=lp; toPrev[1]/=lp;
      const normal=[(toNext[1]-toPrev[1])/2, -(toNext[0]-toPrev[0])/2];
      const L=Math.hypot(normal[0],normal[1])||1; normal[0]/=L; normal[1]/=L;
      return [normal[0], normal[1], 0];
    }}

    async function clampAlongProbe(vertexCart, outwardDirENU, probeMeters, standoffMeters){{
      if (!viewer) {{ console.error('Viewer not initialized'); return vertexCart; }}
      
      // 直接从原始顶点开始，不预设高度
      const groundVertexCart = vertexCart;
      
      const enu = Cesium.Transforms.eastNorthUpToFixedFrame(groundVertexCart);
      const outward = Cesium.Cartesian3.normalize(Cesium.Matrix3.multiplyByVector(
        Cesium.Matrix4.getMatrix3(enu, new Cesium.Matrix3()),
        new Cesium.Cartesian3(outwardDirENU[0], outwardDirENU[1], outwardDirENU[2]),
        new Cesium.Cartesian3()
      ), new Cesium.Cartesian3());

      // 从地面点开始探针
      const probe = Cesium.Cartesian3.add(groundVertexCart, Cesium.Cartesian3.multiplyByScalar(outward, probeMeters, new Cesium.Cartesian3()), new Cesium.Cartesian3());

      let hit = null;
      
      // 检查当前激活的图层
      const isTilesMode = worldTileset && worldTileset.show && !viewer.scene.globe.show;
      const isTerrainMode = viewer.scene.globe.show && (!worldTileset || !worldTileset.show);
      
      // 尝试多种方法获取地面高度
      if (isTilesMode && worldTileset && worldTileset.ready) {{
        try {{
          // 方法1：使用 globe.pick 获取 3D Tiles 表面
          const ray = viewer.camera.getPickRay(Cesium.SceneTransforms.wgs84ToWindowCoordinates(viewer.scene, probe));
          if (ray) {{
            const pickedPosition = viewer.scene.globe.pick(ray, viewer.scene);
            if (pickedPosition) {{
              hit = pickedPosition;
              console.log('✅ Successfully clamped to Google 3D Tiles (globe.pick)');
            }}
          }}
          
          // 方法2：如果方法1失败，使用 clampToHeightMostDetailed
          if (!hit) {{
            const res = viewer.scene.clampToHeightMostDetailed([probe],[worldTileset]); 
            const pts = await res; 
            if(pts && pts[0]) {{
              hit = pts[0];
              console.log('✅ Successfully clamped to Google 3D Tiles (clampToHeight)');
            }}
          }}
          
          // 方法3：如果都失败，使用地形高度作为兜底
          if (!hit) {{
            const cartoProbe = Cesium.Cartographic.fromCartesian(probe);
            const terrainHeight = viewer.scene.globe.getHeight(cartoProbe);
            if(terrainHeight !== undefined && terrainHeight !== null) {{
              hit = Cesium.Cartesian3.fromRadians(cartoProbe.longitude, cartoProbe.latitude, terrainHeight);
              console.log('✅ Clamped to terrain height (fallback)');
            }}
          }}
        }}catch(e){{ 
          console.warn('Failed to clamp to Google 3D Tiles:', e); 
        }}
      }} else if (isTerrainMode) {{
        // 只探测地形
        const cartoProbe = Cesium.Cartographic.fromCartesian(probe);
        const terrainHeight = viewer.scene.globe.getHeight(cartoProbe);
        if(terrainHeight !== undefined && terrainHeight !== null) {{
          hit = Cesium.Cartesian3.fromRadians(cartoProbe.longitude, cartoProbe.latitude, terrainHeight);
          console.log('✅ Clamped to terrain height');
        }}
      }} else {{
        console.warn('⚠️ Layer state unclear, using terrain height');
        const cartoProbe = Cesium.Cartographic.fromCartesian(probe);
        const terrainHeight = viewer.scene.globe.getHeight(cartoProbe);
        if(terrainHeight !== undefined && terrainHeight !== null) {{
          hit = Cesium.Cartesian3.fromRadians(cartoProbe.longitude, cartoProbe.latitude, terrainHeight);
        }}
      }}
      
      // 如果都失败了，使用探针点本身
      if(!hit) {{
        hit = probe;
        console.warn('⚠️ Unable to get surface height, using probe point');
      }}
      
      // 应用后退距离（如果设置为0，则完全贴合表面）
      const finalPos = Cesium.Cartesian3.add(hit, Cesium.Cartesian3.multiplyByScalar(outward, -Math.max(0, standoffMeters), new Cesium.Cartesian3()), new Cesium.Cartesian3());
      
      return finalPos;
    }}

    // ================== 相机控制 ==================
    async function getGroundHeightAtPosition(lon, lat, useCache = true) {{
      if (!viewer) return 0;
      
      // 检查缓存
      const cacheKey = lon.toFixed(6) + ',' + lat.toFixed(6);
      if (useCache && heightCache.has(cacheKey)) {{
        return heightCache.get(cacheKey);
      }}
      
      const position = Cesium.Cartesian3.fromDegrees(lon, lat);
      
      // 检查当前激活的图层
      const isTilesMode = worldTileset && worldTileset.show && !viewer.scene.globe.show;
      const isTerrainMode = viewer.scene.globe.show && (!worldTileset || !worldTileset.show);
      
      let groundHeight = 0;
      
      try {{
        if (isTilesMode && worldTileset && worldTileset.ready) {{
          // 使用 3D Tiles 获取地面高度
          const cartographic = Cesium.Cartographic.fromCartesian(position);
          const terrainHeight = viewer.scene.globe.getHeight(cartographic);
          if (terrainHeight !== undefined && terrainHeight !== null) {{
            groundHeight = terrainHeight;
          }}
        }} else if (isTerrainMode) {{
          // 使用地形获取地面高度
          const cartographic = Cesium.Cartographic.fromCartesian(position);
          const terrainHeight = viewer.scene.globe.getHeight(cartographic);
          if (terrainHeight !== undefined && terrainHeight !== null) {{
            groundHeight = terrainHeight;
          }}
        }}
      }} catch (e) {{
        console.warn('Failed to get ground height:', e);
      }}
      
      // 缓存结果
      heightCache.set(cacheKey, groundHeight);
      return groundHeight;
    }}

    // 加载预生成的观测点并调整到实际地面高度
    async function loadViewpointsFromGeoJSON(geojsonData) {{
      if (!geojsonData || !geojsonData.features || geojsonData.features.length === 0) {{
        console.warn('No viewpoint data found');
        return [];
      }}
      
      const buildingFeature = geojsonData.features[0];
      if (!buildingFeature.properties || !buildingFeature.properties.viewpoints) {{
        console.warn('No viewpoint data in building feature');
        return [];
      }}
      
      const viewpoints = buildingFeature.properties.viewpoints;
      console.log('Loaded ' + viewpoints.length + ' viewpoints from file');
      
      // 获取建筑中心点用于地面高度检测
      const geometry = buildingFeature.geometry;
      if (geometry && geometry.coordinates && geometry.coordinates[0]) {{
        const outerRing = geometry.coordinates[0];
        let centerLon = 0, centerLat = 0;
        for (const [lon, lat] of outerRing) {{
          centerLon += lon;
          centerLat += lat;
        }}
        centerLon /= outerRing.length;
        centerLat /= outerRing.length;
        
        // 获取实际地面高度 - 使用与footprint相同的逻辑
        const centerPosition = Cesium.Cartesian3.fromDegrees(centerLon, centerLat);
        let actualGroundHeight = 0;
        
        // 检查当前激活的图层
        const isTilesMode = worldTileset && worldTileset.show && !viewer.scene.globe.show;
        const isTerrainMode = viewer.scene.globe.show && (!worldTileset || !worldTileset.show);
        
        try {{
          if (isTilesMode && worldTileset && worldTileset.ready) {{
            // 使用与footprint相同的方法获取3D Tiles高度
            const cartographic = Cesium.Cartographic.fromCartesian(centerPosition);
            const terrainHeight = viewer.scene.globe.getHeight(cartographic);
            if (terrainHeight !== undefined && terrainHeight !== null) {{
              actualGroundHeight = terrainHeight;
              console.log('✅ Got ground height using 3D Tiles: ' + actualGroundHeight.toFixed(2) + 'm');
            }}
          }} else if (isTerrainMode) {{
            // 使用地形高度
            const cartographic = Cesium.Cartographic.fromCartesian(centerPosition);
            const terrainHeight = viewer.scene.globe.getHeight(cartographic);
            if (terrainHeight !== undefined && terrainHeight !== null) {{
              actualGroundHeight = terrainHeight;
              console.log('✅ Got ground height using terrain: ' + actualGroundHeight.toFixed(2) + 'm');
            }}
          }}
        }} catch (e) {{
          console.warn('Failed to get ground height:', e);
          // 使用原始方法作为兜底
          actualGroundHeight = await getGroundHeightAtPosition(centerLon, centerLat, false);
        }}
        
        console.log('Final ground height: ' + actualGroundHeight.toFixed(2) + 'm');
        
        // 获取建筑高度用于观测点调整
        const buildingHeight = buildingFeature.properties.height || 50.0;
        console.log('Building height: ' + buildingHeight.toFixed(2) + 'm');
        
        // 获取footprint的最低高度作为基准
        const footprintBaseHeight = currentPreDetectedHeights && currentPreDetectedHeights.length > 0 ? 
          Math.min(...currentPreDetectedHeights[0]) : actualGroundHeight;
        
        console.log('🎯 Using footprint minimum height as baseline: ' + footprintBaseHeight.toFixed(2) + 'm');
        
        // 转换观测点格式并调整到footprint基准高度
        const convertedViewpoints = viewpoints.map((vp, index) => {{
          let adjustedAltitude;
          
          if (vp.floor_idx === 0) {{
            // 基座层：使用footprint的最低高度
            adjustedAltitude = footprintBaseHeight;
            console.log('Base viewpoint adjusted: original=' + vp.alt_m.toFixed(2) + 'm -> footprint baseline=' + footprintBaseHeight.toFixed(2) + 'm');
          }} else {{
            // 其他楼层：footprint基准 + 楼层高度
            const floorHeight = (vp.floor_idx * 3.0) + 0.5; // 每层3米 + 0.5米基础高度
            adjustedAltitude = footprintBaseHeight + floorHeight;
            console.log('Floor' + vp.floor_idx + ' viewpoint adjusted: footprint baseline=' + footprintBaseHeight.toFixed(2) + 'm + floor=' + floorHeight.toFixed(2) + 'm = ' + adjustedAltitude.toFixed(2) + 'm');
          }}
          
          return {{
            view_id: vp.view_id,
            building_id: vp.building_id,
            facade_id: vp.facade_id,
            floor_idx: vp.floor_idx,
            floor_name: vp.floor_name,
            lon: vp.lon,
            lat: vp.lat,
            alt_m: adjustedAltitude, // 使用调整后的高度
            heading: vp.heading,
            pitch: vp.pitch,
            roll: vp.roll,
            fov_deg: vp.fov_deg,
            building_type: vp.building_type,
            height: vp.height,
            osm_id: vp.osm_id,
            ground_height: footprintBaseHeight, // footprint基准高度
            base_height_offset: vp.floor_idx === 0 ? 0 : null,
            floor_height_offset: vp.floor_idx > 0 ? ((vp.floor_idx * 3.0) + 0.5) : null,
            original_alt_m: vp.alt_m // 保存原始高度用于对比
          }};
        }});
        
        console.log('Viewpoint heights adjusted to actual ground baseline');
        return convertedViewpoints;
      }} else {{
        console.warn('Unable to get building geometry, using original height');
        // 如果无法获取建筑几何，使用原始高度
        return viewpoints.map((vp, index) => ({{
          view_id: vp.view_id,
          building_id: vp.building_id,
          facade_id: vp.facade_id,
          floor_idx: vp.floor_idx,
          floor_name: vp.floor_name,
          lon: vp.lon,
          lat: vp.lat,
          alt_m: vp.alt_m,
          heading: vp.heading,
          pitch: vp.pitch,
          roll: vp.roll,
          fov_deg: vp.fov_deg,
          building_type: vp.building_type,
          height: vp.height,
          osm_id: vp.osm_id,
          ground_height: vp.alt_m - ((vp.floor_idx * 3.0) + 1.5),
          base_height_offset: vp.floor_idx === 0 ? 0.5 : null,
          floor_height_offset: vp.floor_idx > 0 ? ((vp.floor_idx * 3.0) + 1.5) : null
        }}));
      }}
    }}
    
    // 输出观测点详细信息方便调试
    function logViewpointInfo(tag, viewpoint) {{
      if (!viewpoint) return;
      try {{
        console.group(`[VIEWPOINT] ${{tag}}`);
        console.log('ID:', viewpoint.view_id);
        console.log('Building ID:', viewpoint.building_id ?? 'unknown');
        console.log('Floor:', `${{viewpoint.floor_name}} (#${{viewpoint.floor_idx}})`);
        console.log('Position:', {{
          lon: viewpoint.lon,
          lat: viewpoint.lat,
          altitude_m: viewpoint.alt_m
        }});
        console.log('Orientation:', {{
          heading_deg: viewpoint.heading,
          pitch_deg: viewpoint.pitch,
          roll_deg: viewpoint.roll,
          fov_deg: viewpoint.fov_deg
        }});
        console.log('Ground height:', viewpoint.ground_height);
        console.log('Floor height offset:', viewpoint.floor_height_offset);
        console.log('Base offset:', viewpoint.base_height_offset);
        console.groupEnd();

        fetch('/viewpoint_log', {{
          method: 'POST',
          headers: {{ 'Content-Type': 'application/json' }},
          body: JSON.stringify({{
            tag,
            ...viewpoint
          }}),
          keepalive: true
        }}).catch(err => console.warn('Unable to report viewpoint info:', err));
      }} catch (err) {{
        console.warn('Failed to output viewpoint info:', err, viewpoint);
      }}
    }}

    // 应用观测点视角
    function applyViewpoint(viewpoint) {{
      if (!viewer || !viewpoint) return;
      
      const position = Cesium.Cartesian3.fromDegrees(
        viewpoint.lon, 
        viewpoint.lat, 
        viewpoint.alt_m
      );
      
      const heading = Cesium.Math.toRadians(viewpoint.heading);
      const pitch = Cesium.Math.toRadians(viewpoint.pitch);
      const roll = Cesium.Math.toRadians(viewpoint.roll);
      
      viewer.camera.setView({{
        destination: position,
        orientation: {{
          heading: heading,
          pitch: pitch,
          roll: roll
        }}
      }});
      
      console.log('Applied viewpoint: ' + viewpoint.view_id + ' (floor: ' + viewpoint.floor_name + ')');
    }}
    
    // 下一个视角
    function nextViewpoint() {{
      if (loadedViewpoints.length === 0) {{
        console.warn('No loaded viewpoints');
        return;
      }}
      
      currentViewpointIndex = (currentViewpointIndex + 1) % loadedViewpoints.length;
      const viewpoint = loadedViewpoints[currentViewpointIndex];
      applyViewpoint(viewpoint);
      logViewpointInfo('Next view', viewpoint);
      
      console.log('Switched to viewpoint ' + (currentViewpointIndex + 1) + '/' + loadedViewpoints.length);
    }}

    // Chrome 网页端防卡死：队列长度上限，避免 base64 积压导致标签页 OOM
    async function waitForScreenshotQueueDrain(maxInQueue) {{
      while (screenshotQueue.length >= maxInQueue) {{ await new Promise(r => setTimeout(r, 120)); }}
    }}

    // 后台按序上传队列中的截图，同一时间只传一张，收到成功才移除，失败则重新入队
    async function processScreenshotQueue() {{
      if (screenshotQueueProcessing || screenshotQueue.length === 0) return;
      screenshotQueueProcessing = true;
      const item = screenshotQueue.shift();
      const payload = {{ building_id: item.buildingId, viewpoint_id: item.viewpointId, image_data: item.image_data }};
      try {{
        const res = await fetch('/save_screenshot', {{
          method: 'POST',
          headers: {{ 'Content-Type': 'application/json' }},
          body: JSON.stringify(payload)
        }});
        const result = await res.json();
        if (result.success) {{
          item.image_data = null;
          console.log('Saved: ' + (result.filename || item.viewpointId));
          tryFreeMemory();
        }} else {{
          console.warn('Save failed:', result.error, '-', item.viewpointId);
          if (item.image_data && item.image_data.length > 200 && !item._retries) {{
            item._retries = 1;
            screenshotQueue.unshift(item);
          }} else {{
            console.error('Dropping screenshot (no valid data):', item.viewpointId);
            item.image_data = null;
          }}
        }}
      }} catch (err) {{
        console.error('Screenshot upload network error', err);
        if (item.image_data && item.image_data.length > 200) {{
          screenshotQueue.unshift(item);
        }}
      }}
      screenshotQueueProcessing = false;
      if (screenshotQueue.length > 0) processScreenshotQueue();
    }}

    // 截图当前视角并跳转到下一视角：先入队再切视角，不等保存；后台队列按序上传，收到成功才移除
    async function screenshotAndGoNext() {{
      if (!viewer || !loadedViewpoints.length) {{
        console.warn('Please load viewpoints first');
        return;
      }}
      const vp = loadedViewpoints[currentViewpointIndex];
      const viewpointId = (vp && vp.view_id) ? vp.view_id : 'view_' + currentViewpointIndex;
      let buildingId = 'current';
      if (currentGeoJSON && currentGeoJSON.features && currentGeoJSON.features[0] && currentGeoJSON.features[0].properties) {{
        const p = currentGeoJSON.features[0].properties;
        buildingId = (p.building_id || p.id || buildingId) + '';
      }}
      const canvas = viewer.scene.canvas;
      if (!canvas) {{ console.error('Canvas not found'); return; }}
      const SCREENSHOT_SIZE = 900;
      let dataURL = '';
      for (let _retry = 0; _retry < 3; _retry++) {{
        viewer.scene.requestRender();
        await new Promise(r => requestAnimationFrame(r));
        if (_retry > 0) await new Promise(r => setTimeout(r, 500));
        const tempCanvas = document.createElement('canvas');
        tempCanvas.width = SCREENSHOT_SIZE;
        tempCanvas.height = SCREENSHOT_SIZE;
        const ctx = tempCanvas.getContext('2d');
        ctx.drawImage(canvas, 0, 0, canvas.width, canvas.height, 0, 0, SCREENSHOT_SIZE, SCREENSHOT_SIZE);
        dataURL = tempCanvas.toDataURL('image/jpeg', 0.30);
        if (dataURL && dataURL.length > 200) break;
        console.warn('Screenshot capture empty, retry', _retry + 1, viewpointId);
      }}
      if (!dataURL || dataURL.length <= 200) {{
        console.error('Screenshot capture failed after 3 retries (WebGL context lost?) -', viewpointId);
        autoRunning = false;
        batchAutoRunning = false;
        return;
      }}
      await waitForScreenshotQueueDrain(3);
      screenshotQueue.push({{ buildingId, viewpointId, image_data: dataURL }});
      processScreenshotQueue();
      nextViewpoint();
      await new Promise(r => setTimeout(r, 20)); // 给下一视角留一帧渲染时间，避免截到上一帧
    }}

    // 动态高度更新机制
    function startHeightMonitoring() {{
      if (heightUpdateInterval) {{
        clearInterval(heightUpdateInterval);
      }}
      
      console.log('Starting dynamic height monitoring...');
      console.log('Building center:', currentBuildingCenter);
      console.log('Viewpoint count:', generatedViewpoints.length);
      
      heightUpdateInterval = setInterval(async () => {{
        if (!currentBuildingCenter || generatedViewpoints.length === 0) {{
          console.log('Skipping height check: missing building center or viewpoints');
          return;
        }}
        
        try {{
          const {{lon, lat}} = currentBuildingCenter;
          
          // 使用与footprint相同的高度检测逻辑
          const centerPosition = Cesium.Cartesian3.fromDegrees(lon, lat);
          let newHeight = 0;
          
          // 检查当前激活的图层
          const isTilesMode = worldTileset && worldTileset.show && !viewer.scene.globe.show;
          const isTerrainMode = viewer.scene.globe.show && (!worldTileset || !worldTileset.show);
          
          if (isTilesMode && worldTileset && worldTileset.ready) {{
            const cartographic = Cesium.Cartographic.fromCartesian(centerPosition);
            const terrainHeight = viewer.scene.globe.getHeight(cartographic);
            if (terrainHeight !== undefined && terrainHeight !== null) {{
              newHeight = terrainHeight;
            }}
          }} else if (isTerrainMode) {{
            const cartographic = Cesium.Cartographic.fromCartesian(centerPosition);
            const terrainHeight = viewer.scene.globe.getHeight(cartographic);
            if (terrainHeight !== undefined && terrainHeight !== null) {{
              newHeight = terrainHeight;
            }}
          }} else {{
            newHeight = await getGroundHeightAtPosition(lon, lat, false);
          }}
          
          const cacheKey = lon.toFixed(6) + ',' + lat.toFixed(6);
          const cachedHeight = heightCache.get(cacheKey) || 0;
          
          console.log('Height check: cached=' + cachedHeight.toFixed(2) + 'm, current=' + newHeight.toFixed(2) + 'm');
          
          // 如果高度变化超过0.5米，更新观测点
          if (Math.abs(newHeight - cachedHeight) > 0.5) {{
            console.log('Ground height changed: ' + cachedHeight.toFixed(2) + 'm -> ' + newHeight.toFixed(2) + 'm');
            await updateViewpointsHeight(newHeight);
          }}
        }} catch (error) {{
          console.error('Height monitoring error:', error);
        }}
      }}, 3000); // 每3秒检查一次
      
      console.log('✅ Dynamic height monitoring started');
    }}

    function stopHeightMonitoring() {{
      if (heightUpdateInterval) {{
        clearInterval(heightUpdateInterval);
        heightUpdateInterval = null;
      }}
    }}

    async function updateViewpointsHeight(newGroundHeight) {{
      if (generatedViewpoints.length === 0) return;
      
      // 获取建筑高度用于观测点调整
      const buildingHeight = generatedViewpoints[0].height || 50.0;
      
      // 更新观测点高度（整体向下移动）
      generatedViewpoints.forEach(vp => {{
        const oldGroundHeight = vp.ground_height;
        const heightDiff = newGroundHeight - oldGroundHeight;
        
        // 根据观测点类型计算新高度
        if (vp.floor_idx === 0) {{
          // 基座层：直接贴合地面
          vp.alt_m = newGroundHeight;
        }} else {{
          // 楼层：地面高度 + 楼层偏移
          vp.alt_m = newGroundHeight + (vp.floor_height_offset || ((vp.floor_idx) * 3.0 + 0.5));
        }}
        
        // 更新地面高度记录
        vp.ground_height = newGroundHeight;
      }});
      
      // 重新渲染观测点
      await renderViewpoints(generatedViewpoints);
      console.log('✅ Updated heights for ' + generatedViewpoints.length + ' viewpoints (moved down by ' + buildingHeight.toFixed(2) + 'm)');
    }}

    // 从任意坐标结构中取出第一个环（>=3 点），用于算 bbox
    function getFirstRingFromGeometry(geom) {{
      if (!geom || !geom.coordinates) return null;
      const c = geom.coordinates;
      if (geom.type === 'Polygon' && Array.isArray(c) && c.length && Array.isArray(c[0])) return c[0];
      if (geom.type === 'MultiPolygon' && Array.isArray(c) && c.length && c[0] && c[0][0]) return c[0][0];
      if (Array.isArray(c) && c.length >= 3 && typeof c[0][0] === 'number') return c;
      if (Array.isArray(c) && c.length && Array.isArray(c[0]) && c[0].length >= 3) return c[0];
      if (Array.isArray(c) && c.length && Array.isArray(c[0]) && Array.isArray(c[0][0]) && c[0][0].length >= 2) return c[0][0];
      return null;
    }}
    // 用当前 GeoJSON 第一个要素的几何设置 lastRect，保证「俯视」等相机操作有可用范围
    function ensureLastRectFromCurrentGeoJSON() {{
      if (!currentGeoJSON || !currentGeoJSON.features || !currentGeoJSON.features.length) {{ console.warn('Top view: no currentGeoJSON or features'); return false; }}
      const ft = currentGeoJSON.features[0];
      const geom = ft && ft.geometry;
      const ring = getFirstRingFromGeometry(geom);
      if (!ring || ring.length < 3) {{ console.warn('Top view: unable to extract ring from geometry', geom ? geom.type : 'no geometry'); return false; }}
      let minLon = 180, maxLon = -180, minLat = 90, maxLat = -90;
      ring.forEach(pt => {{
        const lon = Number(pt[0]), lat = Number(pt[1]);
        if (isFinite(lon) && isFinite(lat)) {{ minLon = Math.min(minLon, lon); maxLon = Math.max(maxLon, lon); minLat = Math.min(minLat, lat); maxLat = Math.max(maxLat, lat); }}
      }});
      if (minLon > maxLon || minLat > maxLat) {{ console.warn('Top view: invalid bounds', minLon, maxLon, minLat, maxLat); return false; }}
      lastRect = Cesium.Rectangle.fromDegrees(minLon, minLat, maxLon, maxLat);
      return true;
    }}

    async function setCameraView(mode) {{
      if (!viewer) return Promise.resolve();
      
      const info = getActiveBuildingInfo();
      let rectToUse = info?.rectangle || lastRect;
      if (!rectToUse && ensureLastRectFromCurrentGeoJSON()) rectToUse = lastRect;
      if (!rectToUse) return Promise.resolve();

      const center = Cesium.Rectangle.center(rectToUse);
      const centerLon = center.longitude * 180 / Math.PI;
      const centerLat = center.latitude * 180 / Math.PI;
      
      let cameraOptions;
      
      switch(mode) {{
        case 'top':
          cameraOptions = {{
            destination: Cesium.Cartesian3.fromDegrees(centerLon, centerLat, 200),
            orientation: {{
              heading: 0,
              pitch: Cesium.Math.toRadians(-90),
              roll: 0
            }},
            duration: 1.0
          }};
          break;
          
        case 'angle':
          cameraOptions = {{
            destination: Cesium.Cartesian3.fromDegrees(centerLon + 0.001, centerLat - 0.001, 150),
            orientation: {{
              heading: Cesium.Math.toRadians(45),
              pitch: Cesium.Math.toRadians(-30),
              roll: 0
            }},
            duration: 1.2
          }};
          break;
          
        case 'low':
          cameraOptions = {{
            destination: Cesium.Cartesian3.fromDegrees(centerLon + 0.0005, centerLat - 0.0005, 50),
            orientation: {{
              heading: Cesium.Math.toRadians(60),
              pitch: Cesium.Math.toRadians(-15),
              roll: 0
            }},
            duration: 1.0
          }};
          break;
          
        case 'ground3m':
          // 从建筑底部开始3米爬升
          const groundHeight = await getGroundHeightAtPosition(centerLon, centerLat);
          const cameraHeight = groundHeight + 3.0; // 地面高度 + 3米
          
          cameraOptions = {{
            destination: Cesium.Cartesian3.fromDegrees(centerLon, centerLat, cameraHeight),
            orientation: {{
              heading: Cesium.Math.toRadians(45),
              pitch: Cesium.Math.toRadians(-20),
              roll: 0
            }},
            duration: 1.5
          }};
          console.log('✅ Camera set to ground height: ' + groundHeight.toFixed(2) + 'm + 3m = ' + cameraHeight.toFixed(2) + 'm');
          break;
      }}
      
      // 返回 Promise，等待 flyTo 完成；若 complete 未触发则超时后也 resolve，避免有的建筑俯视“卡住”
      const durationMs = (cameraOptions.duration || 1) * 1000;
      return new Promise((resolve) => {{
        let done = false;
        const finish = () => {{ if (!done) {{ done = true; resolve(); }} }};
        viewer.camera.flyTo({{
          ...cameraOptions,
          complete: finish
        }});
        setTimeout(finish, durationMs + 2000);
      }});
    }}

    // 点击俯视按钮后等待相机飞行完成（俯视 flyTo 约 1s，多等一点确保状态就绪）
    function waitUntilTopView(timeoutMs) {{
      const waitMs = Math.min(2800, timeoutMs || 5000);
      return new Promise(r => setTimeout(r, waitMs));
    }}

    // ================== LOD1 状态与实体层 ==================
    let features = []; let idx = 0;
    let showDbg=false, showLbl=true, showLOD1=true, showViewpoints=false;
    let probeDist=3.0, standoff=0.0;
    let lastRect=null;
    let generatedViewpoints = []; // 存储生成的观测点
    let heightCache = new Map(); // 高度缓存
    let currentBuildingCenter = null; // 当前建筑中心点
    let heightUpdateInterval = null; // 高度更新定时器
    let loadedViewpoints = []; // 从文件加载的观测点
    let currentViewpointIndex = 0; // 当前视角索引
    let autoRunning = false; // 自动截图流程是否运行中
    let batchAutoRunning = false; // 批量自动是否运行中（停止自动会同时结束批量）
    const screenshotQueue = []; // 截图队列：先入队，后台按序上传，收到成功才移除
    let screenshotQueueProcessing = false; // 是否正在上传，保证同一时间只传一张

    const elInfo=document.getElementById('bldgInfo');
    const elProbe=document.getElementById('probeVal');
    const elStand=document.getElementById('standoffVal');

    const layer = {{ points:[], labels:[], lines:[], lod1:[], viewpoints:[] }};
    function clearLayer(){{ if (viewer) {{ Object.values(layer).forEach(arr=>arr.forEach(e=>viewer.entities.remove(e))); }} layer.points=[];layer.labels=[];layer.lines=[];layer.lod1=[];layer.viewpoints=[]; }}
    function rebuildVisibility(){{ if (viewer) {{ layer.lines.forEach(e=>e.show=showDbg); layer.points.forEach(e=>e.point.show=showDbg); layer.labels.forEach(e=>e.label.show=showLbl); layer.lod1.forEach(e=>e.show=showLOD1); layer.viewpoints.forEach(e=>e.show=showViewpoints); }} }}

    // Chrome 网页端防卡死：内存到阈值就释放，减轻标签页 OOM/卡死（performance.memory 仅 Chrome）
    const MEMORY_THRESHOLD_RATIO = 0.60;
    const MEMORY_THRESHOLD_MB = 750;
    let lastMemoryFreeTime = 0;
    const MEMORY_FREE_COOLDOWN_MS = 15000;
    function getJSHeapMB() {{
      try {{
        if (performance && performance.memory && typeof performance.memory.usedJSHeapSize === 'number')
          return performance.memory.usedJSHeapSize / (1024 * 1024);
      }} catch (e) {{}}
      return 0;
    }}
    function getJSHeapLimitMB() {{
      try {{
        if (performance && performance.memory && typeof performance.memory.jsHeapSizeLimit === 'number')
          return performance.memory.jsHeapSizeLimit / (1024 * 1024);
      }} catch (e) {{}}
      return 0;
    }}
    function tryFreeMemory(force) {{
      const now = Date.now();
      if (!force) {{
        if (now - lastMemoryFreeTime < MEMORY_FREE_COOLDOWN_MS) return;
        const usedMB = getJSHeapMB();
        const limitMB = getJSHeapLimitMB();
        const overRatio = limitMB > 0 && usedMB / limitMB >= MEMORY_THRESHOLD_RATIO;
        const overAbsolute = usedMB >= MEMORY_THRESHOLD_MB;
        if (!overRatio && !overAbsolute) return;
      }}
      lastMemoryFreeTime = now;
      if (!force) console.warn('[Memory] Releasing resources: used=' + getJSHeapMB().toFixed(0) + 'MB');
      if (typeof heightCache !== 'undefined' && heightCache && heightCache.size > 100) heightCache.clear();
      if (viewer) {{
        clearLayer();
        if (worldTileset && worldTileset.show) {{
          const prev = worldTileset.maximumScreenSpaceError;
          worldTileset.maximumScreenSpaceError = 10;
          viewer.scene.requestRender();
          setTimeout(function() {{
            if (worldTileset) worldTileset.maximumScreenSpaceError = Math.min(prev, 2.5);
          }}, 400);
        }}
        viewer.scene.requestRender();
      }}
    }}
    setInterval(function() {{ tryFreeMemory(false); }}, 10000);

    async function renderBuilding(i, fly){{
      if (!viewer) {{ console.error('Viewer not initialized, cannot render building'); return; }}
      
      clearLayer();
      if(!features.length){{ if (elInfo) elInfo.textContent='Building: 0/0'; return; }}
      const ft=features[i]; const ringRaw=getOuterRing(ft); if(!ringRaw){{ alert('No Polygon outer ring found'); return; }}
      const ringDeg=toDegreesRing(ringRaw);

      // 相机框 - 计算建筑中心点
      const pos=ringDeg.slice(0,-1).map(([lon,lat])=>Cesium.Cartesian3.fromDegrees(lon,lat));
      lastRect=Cesium.Rectangle.fromCartesianArray(pos);
      
      if(fly) {{
        setCameraView('angle');
      }}

      // 顶点贴合 - 优先使用预先检测的高度
      const finalPts=[]; const heights=[];
      
      // 使用与viewpoint相同的高度检测方法
      // 计算建筑中心点
      let centerLon = 0, centerLat = 0;
      for(let k=0;k<ringDeg.length-1;k++){{
        const [lon,lat]=ringDeg[k];
        centerLon += lon;
        centerLat += lat;
      }}
      centerLon /= (ringDeg.length - 1);
      centerLat /= (ringDeg.length - 1);
      
      // 获取实际地面高度 - 使用与viewpoint相同的方法
      const centerPosition = Cesium.Cartesian3.fromDegrees(centerLon, centerLat);
      let actualGroundHeight = 0;
      
      // 检查当前激活的图层
      const isTilesMode = worldTileset && worldTileset.show && !viewer.scene.globe.show;
      const isTerrainMode = viewer.scene.globe.show && (!worldTileset || !worldTileset.show);
      
      try {{
        if (isTilesMode && worldTileset && worldTileset.ready) {{
          // 使用与viewpoint相同的方法获取3D Tiles高度
          const cartographic = Cesium.Cartographic.fromCartesian(centerPosition);
          const terrainHeight = viewer.scene.globe.getHeight(cartographic);
          if (terrainHeight !== undefined && terrainHeight !== null) {{
            actualGroundHeight = terrainHeight;
            console.log('✅ Footprint got ground height using 3D Tiles: ' + actualGroundHeight.toFixed(2) + 'm');
          }}
        }} else if (isTerrainMode) {{
          // 使用地形高度
          const cartographic = Cesium.Cartographic.fromCartesian(centerPosition);
          const terrainHeight = viewer.scene.globe.getHeight(cartographic);
          if (terrainHeight !== undefined && terrainHeight !== null) {{
            actualGroundHeight = terrainHeight;
            console.log('✅ Footprint got ground height using terrain: ' + actualGroundHeight.toFixed(2) + 'm');
          }}
        }}
      }} catch (e) {{
        console.warn('Footprint failed to get ground height:', e);
        actualGroundHeight = 0;
      }}
      
      console.log('🎯 Footprint final ground height: ' + actualGroundHeight.toFixed(2) + 'm');
      
      // 构建底部：所有顶点都使用与viewpoint相同的地面高度
      const base = [];
      for(let k=0;k<ringDeg.length-1;k++){{
        const [lon,lat]=ringDeg[k];
        const q = Cesium.Cartesian3.fromRadians(lon, lat, actualGroundHeight);
        base.push(q);
        
        if(showDbg){{
          layer.points.push(viewer.entities.add({{ position:q, point:{{ pixelSize:5, color:Cesium.Color.YELLOW }} }}));
        }}
        if(showLbl){{
          layer.labels.push(viewer.entities.add({{ position:q, label:{{ text:String(k), font:'12px monospace', fillColor:Cesium.Color.WHITE, outlineColor:Cesium.Color.BLACK, outlineWidth:2, style:Cesium.LabelStyle.FILL_AND_OUTLINE }} }}));
        }}
      }}
      base.push(base[0]);

      // LOD1（使用与viewpoint相同的地面高度）
      if(showLOD1 && base.length > 0){{
        layer.lod1.push(viewer.entities.add({{ polygon:{{ hierarchy:new Cesium.PolygonHierarchy(base), extrudedHeight:actualGroundHeight+12.0, material:Cesium.Color.fromBytes(50,180,255,80), outline:true, outlineColor:Cesium.Color.fromBytes(40,120,200,255) }} }}));
        console.log('✅ LOD1 Footprint generated: bottom height=' + actualGroundHeight.toFixed(2) + 'm, top height=' + (actualGroundHeight+12.0).toFixed(2) + 'm');
        console.log('🎯 Footprint bottom height matches viewpoint exactly');
      }}

      if (elInfo) elInfo.textContent = `Building: ${{i+1}}/${{features.length}}`;
      const idxInput = document.getElementById('bldgIndex');
      if (idxInput) idxInput.value = i+1;
      rebuildVisibility();
    }}

    // ================== 观测点生成功能 ==================
    function calculateWallPerpendicular(p0, p1) {{
      const wall_dx = p1[0] - p0[0];
      const wall_dy = p1[1] - p0[1];
      const perp_dx = -wall_dy;
      const perp_dy = wall_dx;
      const length = Math.hypot(perp_dx, perp_dy) || 1.0;
      return [perp_dx / length, perp_dy / length];
    }}

    function segmentWallPoints(p0, p1, margin = 1.0, step = 10.0) {{
      const L = Math.hypot(p1[0] - p0[0], p1[1] - p0[1]);
      const usable = Math.max(0.0, L - 2 * margin);
      
      if (usable < step) {{
        if (usable > 0) {{
          const t = 0.5;
          const x = p0[0] + t * (p1[0] - p0[0]);
          const y = p0[1] + t * (p1[1] - p0[1]);
          return [[x, y]];
        }}
        return [];
      }}
      
      const n = Math.floor(usable / step) + 1;
      const pts = [];
      for (let i = 0; i < n; i++) {{
        const s = margin + i * step;
        if (s > L - margin) break;
        const t = s / L;
        const x = p0[0] + t * (p1[0] - p0[0]);
        const y = p0[1] + t * (p1[1] - p0[1]);
        pts.push([x, y]);
      }}
      return pts;
    }}

    async function generateViewpointsForBuilding(buildingFeature) {{
      if (!viewer) {{ 
        console.error('Viewer not initialized'); 
        return []; 
      }}
      
      console.log('Processing building feature:', buildingFeature);
      
      const geometry = buildingFeature.geometry;
      const properties = buildingFeature.properties || {{}};
      
      console.log('Geometry type:', geometry.type);
      console.log('Coordinate data:', geometry.coordinates ? 'exists' : 'missing');
      
      if (!geometry || geometry.type !== 'Polygon') {{
        console.warn('Invalid building geometry data:', geometry);
        return [];
      }}
      
      if (!geometry.coordinates || !geometry.coordinates[0]) {{
        console.warn('Missing coordinate data');
        return [];
      }}
      
      const outerRing = geometry.coordinates[0];
      console.log('Outer ring point count:', outerRing.length);
      
      if (outerRing.length < 4) {{
        console.warn('Insufficient building outline points:', outerRing.length);
        return [];
      }}
      
      // 计算建筑中心点
      let centerLon = 0, centerLat = 0;
      for (const [lon, lat] of outerRing) {{
        centerLon += lon;
        centerLat += lat;
      }}
      centerLon /= outerRing.length;
      centerLat /= outerRing.length;
      
      // 保存建筑中心点用于动态监控
      currentBuildingCenter = {{lon: centerLon, lat: centerLat}};
      
      // 获取建筑高度
      const buildingHeight = properties.height || 50.0; // 默认50米
      const floorHeight = 3.0; // 每层3米
      const levels = Math.max(1, Math.floor(buildingHeight / floorHeight));
      
      console.log('Building center: (' + centerLon.toFixed(6) + ', ' + centerLat.toFixed(6) + ')');
      console.log('Building height: ' + buildingHeight + 'm, floors: ' + levels);
      
      // 获取地面高度
      const groundHeight = await getGroundHeightAtPosition(centerLon, centerLat);
      console.log('Ground height: ' + groundHeight.toFixed(2) + 'm');
      
      const viewpoints = [];
      const margin = 1.0;
      const wallOffset = 0.8;
      const eyeHeight = 1.5;
      
      // 沿建筑轮廓生成观测点
      for (let i = 0; i < outerRing.length - 1; i++) {{
        const p0 = outerRing[i];
        const p1 = outerRing[i + 1];
        
        // 分段采样墙面点
        const wallPoints = segmentWallPoints(p0, p1, margin, 10.0);
        
        for (const [sx, sy] of wallPoints) {{
          // 计算墙面法向量
          const [perpX, perpY] = calculateWallPerpendicular(p0, p1);
          
          // 计算到建筑中心的向量
          const dx = sx - centerLon;
          const dy = sy - centerLat;
          const dist = Math.hypot(dx, dy) || 1.0;
          
          // 外移观测点
          const offsetX = sx + wallOffset * dx / dist;
          const offsetY = sy + wallOffset * dy / dist;
          
          // 计算朝向角度
          const heading = (Math.atan2(perpX, perpY) * 180 / Math.PI + 360) % 360;
          
          // 生成基座层观测点（从地面高度开始）
          viewpoints.push({{
            view_id: `building_0_facade_${{i}}_floor_0_view_${{viewpoints.length}}`,
            building_id: 0,
            facade_id: i,
            floor_idx: 0,
            floor_name: 'base',
            lon: offsetX,
            lat: offsetY,
            alt_m: groundHeight + 0.5, // 地面高度 + 0.5米
            heading: heading,
            pitch: 0.0,
            roll: 0.0,
            fov_deg: 60.0,
            building_type: properties.building_type || 'unknown',
            height: buildingHeight,
            ground_height: groundHeight,
            base_height_offset: 0.5 // 基座层偏移
          }});
          
          // 生成楼层观测点
          for (let k = 0; k < levels; k++) {{
            const floorHeightCalc = (k + 1) * 3.0 + eyeHeight;
            const altitude = groundHeight + floorHeightCalc;
            
            viewpoints.push({{
              view_id: `building_0_facade_${{i}}_floor_${{k+1}}_view_${{viewpoints.length}}`,
              building_id: 0,
              facade_id: i,
              floor_idx: k + 1,
              floor_name: `floor_${{k+1}}`,
              lon: offsetX,
              lat: offsetY,
              alt_m: altitude,
              heading: heading,
              pitch: 0.0,
              roll: 0.0,
              fov_deg: 60.0,
              building_type: properties.building_type || 'unknown',
              height: buildingHeight,
              ground_height: groundHeight,
              floor_height_offset: floorHeightCalc // 楼层高度偏移
            }});
          }}
        }}
      }}
      
      console.log('Generated ' + viewpoints.length + ' viewpoints');
      return viewpoints;
    }}

    async function renderViewpoints(viewpoints) {{
      if (!viewer) return;
      
      // 清除之前的观测点
      layer.viewpoints.forEach(entity => viewer.entities.remove(entity));
      layer.viewpoints = [];
      
      // 渲染观测点
      viewpoints.forEach((vp, index) => {{
        const position = Cesium.Cartesian3.fromDegrees(vp.lon, vp.lat, vp.alt_m);
        
        // 创建观测点实体
        const entity = viewer.entities.add({{
          position: position,
          point: {{
            pixelSize: 8,
            color: Cesium.Color.CYAN,
            outlineColor: Cesium.Color.BLACK,
            outlineWidth: 2,
            heightReference: Cesium.HeightReference.NONE
          }},
          label: {{
            text: `${{vp.floor_name}}`,
            font: '12px monospace',
            fillColor: Cesium.Color.WHITE,
            outlineColor: Cesium.Color.BLACK,
            outlineWidth: 2,
            style: Cesium.LabelStyle.FILL_AND_OUTLINE,
            pixelOffset: new Cesium.Cartesian2(0, -20)
          }},
          description: `
            <div style="font-family: monospace; font-size: 12px;">
              <strong>Viewpoint Info</strong><br/>
              ID: ${{vp.view_id}}<br/>
              Floor: ${{vp.floor_name}} (${{vp.floor_idx}})<br/>
              Altitude: ${{vp.alt_m.toFixed(2)}}m<br/>
              Heading: ${{vp.heading.toFixed(1)}}°<br/>
              Ground Height: ${{vp.ground_height.toFixed(2)}}m
            </div>
          `
        }});
        
        layer.viewpoints.push(entity);
      }});
      
      rebuildVisibility();
    }}

    // ================== 事件监听器 ==================
    
    // 加载观测点按钮
    document.getElementById('loadViewpoints').addEventListener('click', async ()=>{{
      if (!currentGeoJSON) {{
        console.warn('Please load a GeoJSON file first');
        return;
      }}
      
      console.log('Loading pre-generated viewpoints and adjusting to actual ground height...');
      
      try {{
        const viewpoints = await loadViewpointsFromGeoJSON(currentGeoJSON);
        
        if (viewpoints && viewpoints.length > 0) {{
          loadedViewpoints = viewpoints;
          currentViewpointIndex = 0;
          
          // 应用第一个视角
          applyViewpoint(viewpoints[0]);
          
          // 渲染观测点
          await renderViewpoints(viewpoints);
          showViewpoints = true;
          rebuildVisibility();
          
          // 显示高度调整信息
          const baseViewpoints = viewpoints.filter(vp => vp.floor_idx === 0);
          if (baseViewpoints.length > 0) {{
            const baseHeight = baseViewpoints[0].alt_m;
            const originalHeight = baseViewpoints[0].original_alt_m;
            console.log('Base layer height adjusted: ' + originalHeight.toFixed(2) + 'm -> ' + baseHeight.toFixed(2) + 'm');
          }}
          
          console.log('✅ Successfully loaded and adjusted ' + viewpoints.length + ' viewpoints to actual ground height');
        }} else {{
          console.warn('Failed to load viewpoints, please check file format');
        }}
      }} catch (error) {{
        console.error('Error loading viewpoints:', error);
        console.error('Error loading viewpoints: ' + error.message);
      }}
    }});

    // 下一个视角按钮
    document.getElementById('nextViewpoint').addEventListener('click', ()=>{{
      nextViewpoint();
    }});

    document.getElementById('screenshotAndNext').addEventListener('click', ()=>{{
      screenshotAndGoNext();
    }});

    document.getElementById('stopAuto').addEventListener('click', ()=>{{ autoRunning = false; batchAutoRunning = false; }});

    async function runAuto() {{
      if (autoRunning) {{ console.warn('Auto process already running'); return; }}
      autoRunning = true;
      try {{
        if (!currentGeoJSON) {{
          const f = document.getElementById('geojsonFile').files[0];
          if (!f) {{ console.warn('Please select a GeoJSON file first'); autoRunning = false; return; }}
          const text = await f.text();
          const geojson = JSON.parse(text);
          const rings = extractAllRings(geojson);
          applyFootprintClippingFromRings(rings, geojson);
          await new Promise(r => setTimeout(r, 800));
        }}
        if (!currentGeoJSON || !currentGeoJSON.features || !currentGeoJSON.features.length) {{
          console.warn('Please load a GeoJSON with buildings first'); autoRunning = false; return;
        }}
        // 直接模拟点击「俯视」按钮，与手动一致；再等待相机进入俯视状态
        ensureLastRectFromCurrentGeoJSON();
        const viewTopBtn = document.getElementById('viewTop');
        if (viewTopBtn && hasActiveBuilding()) {{
          console.log('Auto: clicking top view button');
          viewTopBtn.click();
          await waitUntilTopView(5000);
          console.log('Auto: top view ready');
        }} else {{
          console.warn('Auto: unable to execute top view (no building bounds or button)');
        }}
        await new Promise(r => setTimeout(r, 500));
        // 确保当前是 3D Tiles 模式（否则 getTilesetLoadStatus 会因「地形模式」误报 ready）
        if (worldTileset) {{
          viewer.scene.globe.show = false;
          worldTileset.show = true;
        }}
        // 俯视角时必须等底图控制里 3D Tiles 状态变为「就绪」后再继续（只有 worldTileset 显示且统计就绪才算就绪）
        console.log('Auto: waiting for 3D Tiles status to be ready...');
        const tilesTimeout = 60000;
        const tilesStart = Date.now();
        while (true) {{
          const st = getTilesetLoadStatus();
          const tilesActuallyReady = worldTileset && worldTileset.show && st.ready;
          if (tilesActuallyReady) break;
          if (Date.now() - tilesStart > tilesTimeout) {{ console.warn('Waiting for 3D Tiles ready timeout, continuing'); break; }}
          await new Promise(r => setTimeout(r, 500));
        }}
        console.log('Auto: 3D Tiles ready, loading viewpoints');
        // 就绪后先执行加载观测点
        if (loadedViewpoints.length === 0) {{
          let vps = await loadViewpointsFromGeoJSON(currentGeoJSON);
          if (vps && vps.length > 0) {{
            loadedViewpoints = vps;
          }} else {{
            const gen = await generateViewpointsForBuilding(currentGeoJSON.features[0]);
            if (gen && gen.length > 0) {{
              generatedViewpoints = gen;
              loadedViewpoints = gen;
            }} else {{
              console.warn('Unable to get viewpoints, skipping'); autoRunning = false; return;
            }}
          }}
          await new Promise(r => setTimeout(r, 500));
        }}
        if (loadedViewpoints.length === 0) {{ console.warn('No viewpoints available'); autoRunning = false; return; }}
        currentViewpointIndex = 0;
        applyViewpoint(loadedViewpoints[0]);
        await new Promise(r => setTimeout(r, 1000));
        console.log('Auto: starting screenshot and next viewpoint loop');
        const total = loadedViewpoints.length;
        for (let i = 0; i < total && autoRunning; i++) {{
          await screenshotAndGoNext();
          if ((i + 1) % 4 === 0) await waitForScreenshotQueueDrain(1);
          await new Promise(r => setTimeout(r, 20)); // 每张间隔约一帧，保证新视角已绘制再截
        }}
        while (screenshotQueue.length > 0 && autoRunning) {{
          await new Promise(r => setTimeout(r, 200));
        }}
        tryFreeMemory(true);
        if (autoRunning) console.log('Building screenshots completed, total ' + total + ' images (queue saved)');
        else console.log('Auto stopped');
      }} catch (e) {{
        console.error('Auto process error', e);
      }}
      autoRunning = false;
    }}

    const BATCH_DONE_KEY = 'batch_done_';
    function getBatchCompleted(folder) {{
      try {{
        const raw = localStorage.getItem(BATCH_DONE_KEY + folder);
        return raw ? JSON.parse(raw) : [];
      }} catch (e) {{ return []; }}
    }}
    function setBatchCompleted(folder, paths) {{
      try {{ localStorage.setItem(BATCH_DONE_KEY + folder, JSON.stringify(paths)); }} catch (e) {{}}
    }}

    function updateBatchProgress(current, total, label) {{
      const wrap = document.getElementById('batchProgressWrap');
      const fill = document.getElementById('batchProgressFill');
      const text = document.getElementById('batchProgressText');
      wrap.classList.add('active');
      const pct = total > 0 ? Math.round((current / total) * 100) : 0;
      fill.style.width = pct + '%';
      text.textContent = label || (current + ' / ' + total);
    }}
    function hideBatchProgress() {{
      document.getElementById('batchProgressWrap').classList.remove('active');
    }}

    async function runBatchAuto() {{
      const folderInput = document.getElementById('geojsonFolderPath').value.trim().replace(/\\\\/g, '/');
      if (!folderInput) {{ alert('Please enter a folder path (relative to project directory)'); return; }}
      if (batchAutoRunning) {{ console.warn('Batch auto already running'); return; }}
      batchAutoRunning = true;
      try {{
        const res = await fetch('/list_geojson?folder=' + encodeURIComponent(folderInput));
        const data = await res.json();
        if (!res.ok || !data.success) {{
          console.warn(data.error || 'Failed to get file list');
          updateBatchProgress(0, 1, (data.error || 'Failed to get file list'));
          batchAutoRunning = false;
          return;
        }}
        const allPaths = data.paths || [];
        if (allPaths.length === 0) {{
          console.warn('No .json or .geojson files found in this folder');
          updateBatchProgress(0, 1, 'No .json or .geojson files in folder');
          batchAutoRunning = false;
          return;
        }}
        const completed = getBatchCompleted(folderInput);
        const completedSet = new Set(completed);
        const toDoPaths = allPaths.filter(p => !completedSet.has(p));
        const skipCount = allPaths.length - toDoPaths.length;
        if (skipCount > 0) {{
          console.log('Batch auto: skipped ' + skipCount + ' completed, ' + toDoPaths.length + ' remaining');
        }} else {{
          console.log('Batch auto: total ' + toDoPaths.length + ' files, starting processing');
        }}
        if (toDoPaths.length === 0) {{
          updateBatchProgress(allPaths.length, allPaths.length, 'All completed (' + allPaths.length + ' total), click Clear Records to restart');
          batchAutoRunning = false;
          return;
        }}
        updateBatchProgress(0, toDoPaths.length, '0 / ' + toDoPaths.length + '  Preparing...');
        for (let i = 0; i < toDoPaths.length && batchAutoRunning; i++) {{
          const path = toDoPaths[i];
          const current = i + 1;
          updateBatchProgress(i, toDoPaths.length, current + ' / ' + toDoPaths.length + '  Processing: ' + path.split('/').pop());
          document.getElementById('geojsonPath').value = path;
          loadedViewpoints = [];
          generatedViewpoints = [];
          try {{
            const gres = await fetch('/geojson/' + path.split('/').map(encodeURIComponent).join('/'));
            if (!gres.ok) {{ console.warn('Skipped (load failed): ' + path); continue; }}
            const geojson = await gres.json();
            const rings = extractAllRings(geojson);
            applyFootprintClippingFromRings(rings, geojson);
            await new Promise(r => setTimeout(r, 800));
          }} catch (e) {{
            console.warn('Skipped (parse failed): ' + path, e);
            continue;
          }}
          if (!batchAutoRunning) break;
          console.log('Batch auto: [' + current + '/' + toDoPaths.length + '] ' + path);
          await runAuto();
          if (!batchAutoRunning) {{ updateBatchProgress(current, toDoPaths.length, current + ' / ' + toDoPaths.length + '  Stopped'); break; }}
          completed.push(path);
          setBatchCompleted(folderInput, completed);
          updateBatchProgress(current, toDoPaths.length, current + ' / ' + toDoPaths.length + '  Completed: ' + path.split('/').pop());
        }}
        if (batchAutoRunning) {{
          updateBatchProgress(toDoPaths.length, toDoPaths.length, 'All completed, ' + toDoPaths.length + ' files total');
          console.log('Batch auto: all completed, processed ' + toDoPaths.length + ' files');
        }}
      }} catch (e) {{
        console.error('Batch auto error', e);
        updateBatchProgress(0, 1, 'Batch error: ' + e.message);
        hideBatchProgress();
      }}
      batchAutoRunning = false;
    }}

    document.getElementById('autoRun').addEventListener('click', ()=>{{ runAuto(); }});
    document.getElementById('batchAuto').addEventListener('click', ()=>{{ runBatchAuto(); }});
    document.getElementById('batchClearDone').addEventListener('click', ()=>{{
      const folderInput = document.getElementById('geojsonFolderPath').value.trim().replace(/\\\\/g, '/');
      if (!folderInput) {{ alert('Please enter a folder path first'); return; }}
      try {{
        localStorage.removeItem(BATCH_DONE_KEY + folderInput);
        hideBatchProgress();
        alert('Cleared completion records for this folder, batch will restart from beginning');
      }} catch (e) {{ alert('Clear failed: ' + e.message); }}
    }});

    // 生成观测点按钮
    document.getElementById('generateViewpoints').addEventListener('click', async ()=>{{
      if (!currentGeoJSON) {{
        alert('Please load a GeoJSON file first');
        return;
      }}
      
      console.log('Current GeoJSON data:', currentGeoJSON);
      console.log('Feature count:', currentGeoJSON.features ? currentGeoJSON.features.length : 0);
      
      if (!currentGeoJSON.features || currentGeoJSON.features.length === 0) {{
        alert('No building feature data found');
        return;
      }}
      
      const buildingFeature = currentGeoJSON.features[0]; // 取第一个建筑
      console.log('Selected building feature:', buildingFeature);
      
      if (!buildingFeature) {{
        alert('No building data found');
        return;
      }}
      
      console.log('Starting viewpoint generation...');
      
      // 停止之前的监控
      stopHeightMonitoring();
      
      try {{
        const viewpoints = await generateViewpointsForBuilding(buildingFeature);
        console.log('Generated viewpoints:', viewpoints);
        
        generatedViewpoints = viewpoints;
        
        if (viewpoints && viewpoints.length > 0) {{
          await renderViewpoints(viewpoints);
          showViewpoints = true;
          rebuildVisibility();
          
          // 启动动态高度监控
          startHeightMonitoring();
          
          console.log('✅ Successfully generated ' + viewpoints.length + ' viewpoints, dynamic height monitoring started');
        }} else {{
          alert('Failed to generate viewpoints, please check console logs');
        }}
      }} catch (error) {{
        console.error('Error generating viewpoints:', error);
        alert('Error generating viewpoints: ' + error.message);
      }}
    }});

    // 裁剪模式事件
    document.getElementById('loadGeoJSON').addEventListener('click', async ()=>{{
      const pathInput = document.getElementById('geojsonPath').value.trim().replace(/\\\\/g, '/');
      if (pathInput) {{
        try {{
          const res = await fetch('/geojson/' + pathInput);
          if (!res.ok) {{ alert('Load failed: ' + res.status + ' ' + res.statusText); return; }}
          const geojson = await res.json();
          const rings = extractAllRings(geojson);
          applyFootprintClippingFromRings(rings, geojson);
        }} catch (e) {{
          console.error(e);
          alert('Failed to load or parse GeoJSON: ' + e);
        }}
        return;
      }}
      const f = document.getElementById('geojsonFile').files[0];
      if (!f) {{ alert('Please select a GeoJSON file or enter a relative path'); return; }}
      try {{
        const text = await f.text();
        const geojson = JSON.parse(text);
        const rings = extractAllRings(geojson);
        applyFootprintClippingFromRings(rings, geojson);
      }} catch (e) {{
        console.error(e);
        alert('Failed to parse GeoJSON: ' + e);
      }}
    }});

    {"document.getElementById('loadSample')?.addEventListener('click', async ()=>{{ try {{ const res = await fetch('/geojson/"+SAMPLE_NAME+"'); const geojson = await res.json(); const rings = extractAllRings(geojson); applyFootprintClippingFromRings(rings, geojson); }} catch(e){{ console.error(e); alert('Failed to load sample: '+e); }} }});" if HAS_SAMPLE else ""}

    document.getElementById('baselayer').addEventListener('change', (e)=>{{
      const mode = e.target.value;
      if (mode === 'tiles') {{
        // 只显示 Google 3D Tiles，隐藏地形
        viewer.scene.globe.show = false;
        if (worldTileset) {{
          worldTileset.show = true;
          // 确保 3D Tiles 在最前面
          viewer.scene.primitives.raiseToTop(worldTileset);
        }}
        console.log('✅ Switched to Google 3D Tiles mode');
      }} else {{
        // 只显示地形，隐藏 3D Tiles
        viewer.scene.globe.show = true;
        if (worldTileset) worldTileset.show = false;
        console.log('✅ Switched to terrain mode');
      }}
    }});

    document.getElementById('enableClipping').addEventListener('change', ()=>{{
      const enabled = document.getElementById('enableClipping').checked;
      const inverse = document.getElementById('inverseClipping').checked;
      viewer.scene.globe.clippingPolygons.enabled = enabled;
      viewer.scene.globe.clippingPolygons.inverse = inverse;
      if (worldTileset && worldTileset.clippingPolygons) {{
        worldTileset.clippingPolygons.enabled = enabled;
        worldTileset.clippingPolygons.inverse = inverse;
      }}
    }});

    document.getElementById('inverseClipping').addEventListener('change', ()=>{{
      const enabled = document.getElementById('enableClipping').checked;
      const inverse = document.getElementById('inverseClipping').checked;
      viewer.scene.globe.clippingPolygons.enabled = enabled;
      viewer.scene.globe.clippingPolygons.inverse = inverse;
      if (worldTileset && worldTileset.clippingPolygons) {{
        worldTileset.clippingPolygons.enabled = enabled;
        worldTileset.clippingPolygons.inverse = inverse;
      }}
    }});

    document.getElementById('clearClipping').addEventListener('click', ()=>{{
      viewer.scene.globe.clippingPolygons.removeAll();
      if (worldTileset && worldTileset.clippingPolygons) worldTileset.clippingPolygons.removeAll();
    }});

    document.getElementById('stopMonitoring').addEventListener('click', ()=>{{
      stopHeightMonitoring();
      console.log('✅ Dynamic height monitoring stopped');
    }});

    // 相机视角控制
    const hasActiveBuilding = () => !!(getActiveBuildingInfo() || lastRect);
    document.getElementById('viewTop')?.addEventListener('click', ()=>{{ if (hasActiveBuilding()) setCameraView('top'); else console.warn('⚠️ Please load building data first'); }});
    document.getElementById('viewAngle')?.addEventListener('click', ()=>{{ if (hasActiveBuilding()) setCameraView('angle'); else console.warn('⚠️ Please load building data first'); }});
    document.getElementById('viewLow')?.addEventListener('click', ()=>{{ if (hasActiveBuilding()) setCameraView('low'); else console.warn('⚠️ Please load building data first'); }});
    document.getElementById('viewGround3m')?.addEventListener('click', async ()=>{{ if (hasActiveBuilding()) await setCameraView('ground3m'); else console.warn('⚠️ Please load building data first'); }});
    document.getElementById('resetCam')?.addEventListener('click', ()=>{{ if (hasActiveBuilding()) setCameraView('angle'); else console.warn('⚠️ Please load building data first'); }});

    // 强制3D Tiles模式按钮
    document.getElementById('force3DTilesMode').addEventListener('click', ()=>{{
      if (worldTileset) {{
        viewer.scene.globe.show = false;
        viewer.scene.globe.enableLighting = false;
        viewer.scene.globe.depthTestAgainstTerrain = false;
        worldTileset.show = true;
        console.log('✅ Forced switch to 3D Tiles mode, terrain completely disabled');
      }} else {{
        console.warn('⚠️ 3D Tiles not loaded');
      }}
    }});

    function waitForTilesetReady(tileset, timeoutMs = 2000) {{
      if (!tileset) {{
        return Promise.resolve();
      }}
      const stats = tileset._statistics;
      if (!stats || (stats.numberOfPendingRequests === 0 && stats.numberOfTilesProcessing === 0)) {{
        return Promise.resolve();
      }}
      return new Promise(resolve => {{
        const start = performance.now();
        const remove = viewer.scene.postRender.addEventListener(() => {{
          const stats = tileset._statistics;
          if (!stats || (stats.numberOfPendingRequests === 0 && stats.numberOfTilesProcessing === 0)) {{
            remove();
            resolve();
          }} else if (performance.now() - start > timeoutMs) {{
            console.warn('Waiting for Tileset timeout, continuing');
            remove();
            resolve();
          }}
        }});
        viewer.scene.requestRender();
      }});
    }}

    function getTilesetLoadStatus() {{
      if (!worldTileset || !worldTileset.show) return {{ ready: true, label: 'Terrain Mode', pending: 0, processing: 0, loaded: 0 }};
      const s = worldTileset._statistics;
      if (!s) return {{ ready: false, label: 'Loading stats...', pending: 0, processing: 0, loaded: 0 }};
      const pending = s.numberOfPendingRequests || 0;
      const processing = s.numberOfTilesProcessing || 0;
      const loaded = s.numberOfTilesLoaded ?? s.numberOfTilesWithContentReady ?? 0;
      const ready = pending === 0 && processing === 0;
      const label = ready ? 'Ready' : 'Loading (pending ' + pending + ', processing ' + processing + ')';
      return {{ ready, label, pending, processing, loaded }};
    }}

    function updateTilesetStatusDisplay() {{
      const el = document.getElementById('tilesetStatus');
      if (!el) return;
      const st = getTilesetLoadStatus();
      el.textContent = st.label;
      el.style.background = st.ready ? '#e8f5e9' : '#fff3e0';
      el.style.color = st.ready ? '#2e7d32' : '#e65100';
    }}

    setInterval(updateTilesetStatusDisplay, 1000);

    // 计算当前 GeoJSON 的包围矩形和中心点
    function getActiveBuildingInfo() {{
      if (!currentGeoJSON || !currentGeoJSON.features || !currentGeoJSON.features.length) return null;
      const feature = currentGeoJSON.features[0];
      const rings = extractAllRings(feature);
      if (!rings || !rings.length) return null;
      const outerRing = rings[0];
      if (!outerRing || outerRing.length < 4) return null;

      let minLon = 180, maxLon = -180, minLat = 90, maxLat = -90;
      for (const pt of outerRing) {{
        const lon = Number(pt[0]);
        const lat = Number(pt[1]);
        if (!isFinite(lon) || !isFinite(lat)) continue;
        minLon = Math.min(minLon, lon);
        maxLon = Math.max(maxLon, lon);
        minLat = Math.min(minLat, lat);
        maxLat = Math.max(maxLat, lat);
      }}

      if (minLon > maxLon || minLat > maxLat) return null;

      return {{
        rectangle: Cesium.Rectangle.fromDegrees(minLon, minLat, maxLon, maxLat),
        center: {{
          lon: (minLon + maxLon) / 2,
          lat: (minLat + maxLat) / 2
        }}
      }};
    }}
  </script>
</body>
</html>
"""

@app.route("/")
def index():
    return Response(HTML, mimetype="text/html")


@app.route("/favicon.ico")
def favicon():
    return Response(status=204)


SCRIPT_DIR = os.path.dirname(__file__)
OUTPUT_SUBDIR = "screenshots"


def _get_screenshots_dir() -> str:
    return os.path.join(SCRIPT_DIR, OUTPUT_SUBDIR)


@app.route("/save_screenshot", methods=["POST"])
def save_screenshot():
    """保存单张截图到 screenshots 文件夹（同步写入，保证保存成功）"""
    try:
        def sanitize(name):
            return re.sub(r"[^a-zA-Z0-9_-]", "_", str(name or "unknown"))

        data = request.get_json(silent=True) or {}
        building_id = sanitize(data.get("building_id", "current"))
        viewpoint_id = sanitize(data.get("viewpoint_id", "view"))
        image_data = data.get("image_data", "")
        if not image_data:
            return jsonify({"success": False, "error": "Missing image_data"}), 400
        if "," in image_data:
            image_data = image_data.split(",", 1)[1]
        raw = base64.b64decode(image_data)
        screenshots_dir = _get_screenshots_dir()
        os.makedirs(screenshots_dir, exist_ok=True)
        filename = f"{building_id}_{viewpoint_id}.jpg"
        filepath = os.path.join(screenshots_dir, filename)
        with open(filepath, "wb") as f:
            f.write(raw)
        print(f"[SAVE] Screenshot saved: {filename}")
        return jsonify({"success": True, "filename": filename, "path": filepath})
    except Exception as e:
        import traceback
        print(f"[ERROR] Failed to save screenshot: {e}\n{traceback.format_exc()}")
        return jsonify({"success": False, "error": str(e)}), 500


def _safe_path(base_dir: str, relative_path: str) -> str:
    """
    Resolve a path inside base_dir and ensure there is no directory traversal.
    """
    base_dir = os.path.abspath(base_dir)
    target_path = os.path.abspath(os.path.join(base_dir, relative_path))
    if not target_path.startswith(base_dir + os.sep):
        raise FileNotFoundError("Invalid path")
    if not os.path.exists(target_path):
        raise FileNotFoundError("File not found")
    return target_path

@app.route("/list_geojson")
def list_geojson_in_folder():
    """列出文件夹内所有 .json/.geojson 文件的相对路径（相对项目目录）"""
    try:
        folder = request.args.get("folder", "").strip().replace("\\", "/").rstrip("/")
        if not folder:
            return jsonify({"success": False, "error": "Missing folder parameter"}), 400
        base = os.path.dirname(__file__)
        full_dir = _safe_path(base, folder)
        if not os.path.isdir(full_dir):
            return jsonify({"success": False, "error": "Not a folder or does not exist"}), 400
        rel_paths = []
        for name in sorted(os.listdir(full_dir)):
            if name.endswith(".json") or name.endswith(".geojson"):
                rel_paths.append(folder + "/" + name)
        return jsonify({"success": True, "paths": rel_paths})
    except FileNotFoundError as e:
        return jsonify({"success": False, "error": str(e)}), 404
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/set_output_dir", methods=["POST"])
def set_output_dir():
    """设置截图输出子目录（相对脚本目录）"""
    global OUTPUT_SUBDIR
    try:
        data = request.get_json(silent=True) or {}
        name = str(data.get("name", "")).strip()
        if not name:
            return jsonify({"success": False, "error": "Missing name"}), 400
        # Only allow safe folder names
        safe = re.sub(r"[^a-zA-Z0-9_-]", "", name)
        if not safe:
            return jsonify({"success": False, "error": "Invalid name"}), 400
        OUTPUT_SUBDIR = safe
        os.makedirs(_get_screenshots_dir(), exist_ok=True)
        print(f"[SET_OUTPUT] Output dir set to: {OUTPUT_SUBDIR}")
        return jsonify({"success": True, "dir": OUTPUT_SUBDIR})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/geojson/<path:fname>")
def serve_geojson(fname):
    try:
        full_path = _safe_path(os.path.dirname(__file__), fname)
        with open(full_path, "r", encoding="utf-8") as fp:
            data = fp.read()
        return Response(data, mimetype="application/json")
    except FileNotFoundError:
        return Response("Not Found", status=404)

@app.route("/individual_buildings/buildings_list.json")
def serve_buildings_list():
    try:
        full_path = _safe_path(
            os.path.join(os.path.dirname(__file__), "individual_buildings"),
            "buildings_list.json",
        )
        with open(full_path, "r", encoding="utf-8") as fp:
            content = fp.read()
        return Response(content, mimetype="application/json")
    except FileNotFoundError:
        return Response("Not Found", status=404)

@app.route("/individual_buildings/<path:fname>")
def serve_individual_building(fname):
    try:
        full_path = _safe_path(
            os.path.join(os.path.dirname(__file__), "individual_buildings"),
            fname,
        )
        with open(full_path, "r", encoding="utf-8") as fp:
            content = fp.read()
        return Response(content, mimetype="application/json")
    except FileNotFoundError:
        return Response("Not Found", status=404)

@app.route("/client_error", methods=["POST"])
def client_error():
    """记录前端上报的错误，便于排查"""
    try:
        data = request.get_json(silent=True) or {}
        message = data.get("message", "")
        source = data.get("source", "")
        lineno = data.get("lineno")
        colno = data.get("colno")
        print(f"[CLIENT_ERROR] {message} @ {source}:{lineno}:{colno}")
        return jsonify({"status": "ok"})
    except Exception as e:
        print(f"[CLIENT_ERROR] Failed: {e}")
        return jsonify({"status": "error", "error": str(e)}), 500

@app.route("/viewpoint_log", methods=["POST"])
def viewpoint_log():
    """记录前端上报的观测点信息"""
    try:
        data = request.get_json(silent=True) or {}
        tag = data.get("tag", "unknown")
        view_id = data.get("view_id")
        building_id = data.get("building_id")
        floor_name = data.get("floor_name")
        floor_idx = data.get("floor_idx")
        lon = data.get("lon")
        lat = data.get("lat")
        alt_m = data.get("alt_m")
        heading = data.get("heading")
        pitch = data.get("pitch")
        roll = data.get("roll")
        fov_deg = data.get("fov_deg")
        ground_height = data.get("ground_height")

        summary = (
            f"[VIEWPOINT_LOG] {tag} | "
            f"ID={view_id} | Building={building_id} | Floor={floor_name}(#{floor_idx}) | "
            f"Position(lon={lon}, lat={lat}, alt={alt_m}) | "
            f"Orientation(heading={heading}, pitch={pitch}, roll={roll}, fov={fov_deg}) | "
            f"Ground height={ground_height}"
        )
        print(summary)
        print(f"  facade_id={data.get('facade_id')}  osm_id={data.get('osm_id')}")
        print(f"  building_type={data.get('building_type')}  building_height={data.get('height')}")
        print(f"  floor_height_offset={data.get('floor_height_offset')}  base_height_offset={data.get('base_height_offset')}")
        print(f"  original_alt_m={data.get('original_alt_m')}")
        print("  Full data:")
        import json as _json  # 避免与上方 json 同名
        print(_json.dumps(data, ensure_ascii=False, indent=2))
        return jsonify({"status": "ok"})
    except Exception as e:
        print(f"[VIEWPOINT_LOG] Failed: {e}")
        return jsonify({"status": "error", "error": str(e)}), 500

if __name__ == "__main__":
    print("Serving on http://127.0.0.1:5000  (Ctrl+C to stop)")
    if HAS_SAMPLE:
        print(f"Local sample detected: {SAMPLE_NAME}; click 'Load Sample' on the page.")
    print("Features: 1) Clipping Mode: GeoJSON polygon clipping for 3D Tiles and terrain")
    print("          2) LOD1 Mode: Single building footprint clamping + LOD1 extrusion")
    app.run(host="127.0.0.1", port=5000, debug=False)