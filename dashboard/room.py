"""The situation room page (Steven, 12-20): /room draws pipeline/room.data, refreshed every minute; /room/live is
what is running right now (refreshed every 15 seconds). Read-only."""
from __future__ import annotations

import datetime as dt

from flask import jsonify, render_template


def register(app, root, cfg):
    from pipeline import room

    @app.route("/room")
    def room_page():
        return render_template("room.html")

    @app.route("/room/data.json")
    def room_data():
        return jsonify(room.data(root, cfg, dt.date.today().isoformat()))

    @app.route("/room/live.json")
    def room_live():
        return jsonify(room.live(root, cfg))
