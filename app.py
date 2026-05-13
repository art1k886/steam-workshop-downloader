import os
import subprocess
import re
import shutil
import zipfile
import threading
from flask import Flask, render_template_string, request, send_file, jsonify

app = Flask(__name__)

# --- НАСТРОЙКИ ---
STEAMCMD_PATH = r"C:\steamcmd\steamcmd.exe"
DOWNLOAD_DIR = os.path.join(os.getcwd(), "downloads")
if not os.path.exists(DOWNLOAD_DIR): os.makedirs(DOWNLOAD_DIR)

# Глобальный словарь для отслеживания прогресса разных сессий
progress_data = {"percent": 0, "status": "Ожидание", "ready": False, "filename": ""}

def stream_stdout(pipe):
    """Парсит вывод SteamCMD и ищет проценты загрузки"""
    global progress_data
    for line in iter(pipe.readline, b''):
        line_str = line.decode('utf-8', errors='ignore')
        print(line_str.strip()) # Дублируем в консоль для отладки
        
        # Ищем паттерны типа "redirecting", "downloading", "progress"
        if "downloading" in line_str.lower():
            progress_data["status"] = "Загрузка файлов из Steam..."
        
        # Ищем проценты (например, "34.55%")
        match = re.search(r"(\d+\.\d+)%", line_str)
        if match:
            progress_data["percent"] = float(match.group(1))

def run_steamcmd(app_id, item_id):
    global progress_data
    progress_data = {"percent": 0, "status": "Запуск SteamCMD...", "ready": False, "filename": ""}
    
    steam_dir = os.path.dirname(STEAMCMD_PATH)
    item_path = os.path.join(steam_dir, "steamapps", "workshop", "content", str(app_id), str(item_id))
    
    if os.path.exists(item_path):
        shutil.rmtree(item_path)

    # Запускаем SteamCMD
    # Используй свой ЛОГИН вместо anonymous если код 7 повторяется
    cmd = [STEAMCMD_PATH, "+login", "anonymous", "+workshop_download_item", str(app_id), str(item_id), "+quit"]
    
    process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    
    # Читаем лог в отдельном потоке, чтобы не блокировать процесс
    thread = threading.Thread(target=stream_stdout, args=(process.stdout,))
    thread.start()
    process.wait()
    thread.join()

    if os.path.exists(item_path):
        progress_data["status"] = "Упаковка в ZIP..."
        progress_data["percent"] = 95
        zip_name = f"workshop_{item_id}.zip"
        zip_path = os.path.join(DOWNLOAD_DIR, zip_name)
        
        with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zipf:
            for root, dirs, files in os.walk(item_path):
                for file in files:
                    zipf.write(os.path.join(root, file), os.path.relpath(os.path.join(root, file), item_path))
        
        progress_data["percent"] = 100
        progress_data["status"] = "Готово!"
        progress_data["ready"] = True
        progress_data["filename"] = zip_name
    else:
        progress_data["status"] = "Ошибка: Файл не найден. Проверьте логин/AppID."
        progress_data["percent"] = 0

# --- МАРШРУТЫ ---

@app.route('/')
def index():
    return render_template_string(HTML_PAGE)

@app.route('/start', methods=['POST'])
def start():
    data = request.json
    threading.Thread(target=run_steamcmd, args=(data['appid'], data['itemid'])).start()
    return jsonify({"started": True})

@app.route('/progress')
def progress():
    return jsonify(progress_data)

@app.route('/download/<filename>')
def download(filename):
    return send_file(os.path.join(DOWNLOAD_DIR, filename), as_attachment=True)

# --- HTML ИНТЕРФЕЙС ---
HTML_PAGE = """
<!DOCTYPE html>
<html>
<head>
    <title>Workshop Downloader Pro</title>
    <style>
        body { font-family: 'Segoe UI', sans-serif; background: #1b2838; color: white; display: flex; justify-content: center; align-items: center; height: 100vh; margin: 0; }
        .card { background: #2a475e; padding: 30px; border-radius: 15px; width: 450px; box-shadow: 0 15px 35px rgba(0,0,0,0.6); }
        input { width: 100%; padding: 12px; margin: 10px 0; border-radius: 6px; border: none; background: #171a21; color: white; box-sizing: border-box; }
        button { width: 100%; padding: 15px; background: #66c0f4; border: none; color: white; font-weight: bold; cursor: pointer; border-radius: 6px; transition: 0.3s; }
        button:hover { background: #47a1d5; }
        button:disabled { background: #445; opacity: 0.6; }
        
        .progress-container { margin-top: 25px; display: none; }
        .progress-bg { background: #171a21; height: 20px; border-radius: 10px; overflow: hidden; position: relative; }
        .progress-bar { background: linear-gradient(90deg, #66c0f4, #4ca34c); height: 100%; width: 0%; transition: width 0.4s ease; }
        #status-text { text-align: center; font-size: 14px; margin-bottom: 8px; color: #c7d5e0; }
    </style>
</head>
<body>
    <div class="card">
        <h2 style="margin-top:0">Workshop Downloader</h2>
        <input type="text" id="url" placeholder="Ссылка на мод Steam...">
        <input type="number" id="appid" placeholder="AppID (например, 552100)">
        <button id="mainBtn" onclick="initDownload()">Скачать мод</button>

        <div class="progress-container" id="progCont">
            <div id="status-text">Инициализация...</div>
            <div class="progress-bg">
                <div class="progress-bar" id="bar"></div>
            </div>
        </div>
    </div>

    <script>
        let pollInterval;

        async function initDownload() {
            const url = document.getElementById('url').value;
            const appid = document.getElementById('appid').value;
            const itemid = url.split('id=')[1]?.split('&')[0];

            if(!itemid || !appid) return alert("Проверьте ссылку и AppID!");

            document.getElementById('mainBtn').disabled = true;
            document.getElementById('progCont').style.display = 'block';

            await fetch('/start', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({appid, itemid})
            });

            pollInterval = setInterval(updateProgress, 1000);
        }

        async function updateProgress() {
            const res = await fetch('/progress');
            const data = await res.json();

            document.getElementById('bar').style.width = data.percent + '%';
            document.getElementById('status-text').innerText = data.status + ' (' + Math.round(data.percent) + '%)';

            if (data.ready) {
                clearInterval(pollInterval);
                window.location.href = '/download/' + data.filename;
                document.getElementById('mainBtn').disabled = false;
            }
            
            if (data.status.includes("Ошибка")) {
                clearInterval(pollInterval);
                document.getElementById('mainBtn').disabled = false;
            }
        }
    </script>
</body>
</html>
"""

if __name__ == '__main__':
    app.run(debug=True, port=5000)