"""Social Posts Tracker (Facebook + TikTok) -> dashboard, Excel/CSV/JSON/HTML, photo/video files.

    pip install -r requirements.txt
    put APIFY_TOKEN=... in a .env file (see .env.example), then:  python app.py
"""
from flask import Flask

import media
from config import TOKEN
from routes import bp


def create_app():
    app = Flask(__name__, static_folder="static", static_url_path="/static")
    app.json.sort_keys = False  # keep columns in COLUMNS order
    app.register_blueprint(bp)

    @app.get("/")
    def home():
        return app.send_static_file("index.html")

    return app


if __name__ == "__main__":
    if not TOKEN:
        raise SystemExit("Set APIFY_TOKEN (in a .env file or as an environment variable) first.")
    print("ffmpeg:", media.find_ffmpeg() or "NOT FOUND (videos with separate audio will stay silent)")
    create_app().run(host="127.0.0.1", port=5000)
