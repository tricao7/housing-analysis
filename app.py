import os
from datetime import datetime, timedelta

from flask import Flask, g, render_template, request

app = Flask(__name__)

if __name__ == "__main__":
    port = int(os.getenv("PORT", 8080))
    app.run(host="0.0.0.0", port=port, debug=True)
