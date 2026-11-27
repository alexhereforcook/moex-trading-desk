"""Start the desk: python3 run.py  ->  opens http://127.0.0.1:8000 in the browser."""
import threading
import webbrowser

import uvicorn

HOST, PORT = "127.0.0.1", 8000

if __name__ == "__main__":
    threading.Timer(1.5, lambda: webbrowser.open(f"http://{HOST}:{PORT}")).start()
    uvicorn.run("app.server:app", host=HOST, port=PORT)
