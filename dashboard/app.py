import json
import logging
import os
import signal
import subprocess
import sys
import threading

from flask import Flask, jsonify, render_template, request
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BOT_SCRIPT = os.path.join(BASE_DIR, 'bot', 'main.py')
LOG_FILE = os.path.join(BASE_DIR, 'bot.log')
CONFIG_PATH = os.path.join(BASE_DIR, 'config.json')
STATE_FILE = os.path.join(BASE_DIR, '.bot_state')

app = Flask(__name__)
app.secret_key = os.getenv('DASHBOARD_SECRET', 'change-me-in-env')

_bot_process = None
_bot_lock = threading.Lock()

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# State helpers
# ---------------------------------------------------------------------------

def get_desired_state() -> str:
    try:
        with open(STATE_FILE) as f:
            return f.read().strip()
    except FileNotFoundError:
        return 'stopped'


def set_desired_state(state: str):
    with open(STATE_FILE, 'w') as f:
        f.write(state)


def is_bot_running() -> bool:
    return _bot_process is not None and _bot_process.poll() is None


# ---------------------------------------------------------------------------
# Process management
# ---------------------------------------------------------------------------

def _start_bot_process():
    global _bot_process
    log_fh = open(LOG_FILE, 'a', encoding='utf-8')
    _bot_process = subprocess.Popen(
        [sys.executable, '-u', BOT_SCRIPT],
        stdout=log_fh,
        stderr=subprocess.STDOUT,
        cwd=BASE_DIR,
    )
    logger.info(f'Bot started (PID {_bot_process.pid})')


def _stop_bot_process():
    global _bot_process
    if _bot_process and _bot_process.poll() is None:
        _bot_process.terminate()
        try:
            _bot_process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            _bot_process.kill()
    logger.info('Bot stopped')


# ---------------------------------------------------------------------------
# Auto-restart on dashboard startup
# ---------------------------------------------------------------------------

if get_desired_state() == 'running':
    _start_bot_process()


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.route('/')
def index():
    cfg = load_config()
    return render_template('index.html', config=cfg, running=is_bot_running())


@app.route('/start', methods=['POST'])
def start_bot():
    with _bot_lock:
        if not is_bot_running():
            _start_bot_process()
            set_desired_state('running')
    return jsonify({'running': True})


@app.route('/stop', methods=['POST'])
def stop_bot():
    with _bot_lock:
        _stop_bot_process()
        set_desired_state('stopped')
    return jsonify({'running': False})


@app.route('/status')
def status():
    return jsonify({'running': is_bot_running()})


@app.route('/logs')
def logs():
    n = int(request.args.get('lines', 100))
    try:
        with open(LOG_FILE, 'r', encoding='utf-8') as f:
            lines = f.readlines()
        return jsonify({'logs': ''.join(lines[-n:])})
    except FileNotFoundError:
        return jsonify({'logs': ''})


@app.route('/config', methods=['GET'])
def get_config():
    return jsonify(load_config())


@app.route('/config', methods=['POST'])
def update_config():
    new_cfg = request.get_json(force=True)
    if not new_cfg:
        return jsonify({'error': 'Invalid JSON'}), 400
    save_config(new_cfg)
    return jsonify({'status': 'saved'})


# ---------------------------------------------------------------------------
# Config helpers
# ---------------------------------------------------------------------------

def load_config() -> dict:
    with open(CONFIG_PATH, 'r', encoding='utf-8') as f:
        return json.load(f)


def save_config(cfg: dict):
    with open(CONFIG_PATH, 'w', encoding='utf-8') as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------------------

if __name__ == '__main__':
    port = int(os.getenv('DASHBOARD_PORT', 5000))
    app.run(host='0.0.0.0', port=port, debug=False)
