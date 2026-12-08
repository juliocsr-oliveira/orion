import os, threading, webbrowser
import uvicorn

os.chdir(os.path.dirname(os.path.abspath(__file__)))
threading.Timer(1.5, lambda: webbrowser.open("http://127.0.0.1:8000")).start()
uvicorn.run("app:app", host="127.0.0.1", port=8080)
