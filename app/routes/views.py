from flask import Blueprint, render_template, request

from app.config import Config

views_bp = Blueprint("views", __name__)


@views_bp.get("/")
def index():
    return render_template("index.html", mode=Config.data_source())


@views_bp.get("/history")
def history_page():
    return render_template("history.html", mode=Config.data_source())


@views_bp.get("/conditions")
def conditions_page():
    return render_template("conditions.html", mode=Config.data_source())


@views_bp.get("/guide")
def guide_page():
    return render_template("guide.html", mode=Config.data_source())


@views_bp.get("/alerts")
def alerts_page():
    return render_template("alerts.html", mode=Config.data_source())


@views_bp.get("/match/<int:match_id>")
def match_page(match_id: int):
    return render_template("match.html", match_id=match_id, mode=Config.data_source())


@views_bp.get("/compare")
def compare_page():
    a = request.args.get("a", type=int)
    b = request.args.get("b", type=int)
    return render_template(
        "compare.html",
        mode=Config.data_source(),
        match_a=a,
        match_b=b,
    )


@views_bp.get("/status")
def status_page():
    return render_template("status.html", mode=Config.data_source())
